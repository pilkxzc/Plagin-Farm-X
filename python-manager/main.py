import asyncio
import uuid
from collections import deque
from typing import Dict, Deque, List, Optional, Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Body
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"]
    ,
    allow_headers=["*"]
)

# Models
class Account(BaseModel):
    account_hash: str
    nickname: Optional[str] = None
    status: str = "active"


class TaskAction(BaseModel):
    type: str  # VIEW | LIKE | COMMENT
    count: int
    wait: Optional[List[int]] = None  # [min, max]
    selector: Optional[str] = None


class Task(BaseModel):
    id: str
    url: str
    actions: List[TaskAction]
    batch_size: int = 5
    status: str = "pending"


class Execution(BaseModel):
    id: str
    task_id: str
    action_type: str
    account_hash: Optional[str] = None
    status: str = "queued"  # queued | running | success | failed
    logs: List[str] = []
    error: Optional[str] = None


class CreateAccountRequest(BaseModel):
    account_hash: str
    nickname: Optional[str] = None


class CreateTaskRequest(BaseModel):
    url: str
    actions: List[TaskAction]
    batch_size: Optional[int] = 5


# State
class State:
    def __init__(self) -> None:
        self.accounts: Dict[str, Account] = {}
        self.tasks: Dict[str, Task] = {}
        self.executions: Dict[str, Execution] = {}
        self.exec_queue: Deque[str] = deque()
        self.agent_connections: Dict[str, WebSocket] = {}
        self.round_robin: Deque[str] = deque()
        self.lock = asyncio.Lock()

    def log_execution(self, execution_id: str, message: str) -> None:
        exe = self.executions.get(execution_id)
        if not exe:
            return
        exe.logs = exe.logs + [message]


state = State()


# Helpers
async def build_commands(execution_id: str, url: str, action: TaskAction) -> List[Dict[str, Any]]:
    cmds: List[Dict[str, Any]] = []
    cmds.append({
        "type": "open_url",
        "command_id": str(uuid.uuid4()),
        "execution_id": execution_id,
        "params": {"url": url}
    })

    if action.wait:
        mins, maxs = action.wait
        cmds.append({
            "type": "wait",
            "command_id": str(uuid.uuid4()),
            "execution_id": execution_id,
            "params": {"seconds": mins}  # agent may randomize, but we send min to keep simple
        })

    if action.type in ("LIKE", "COMMENT"):
        cmds.append({
            "type": "click",
            "command_id": str(uuid.uuid4()),
            "execution_id": execution_id,
            "params": {"selector": action.selector or '[data-testid="like"]'}
        })

    cmds.append({
        "type": "close",
        "command_id": str(uuid.uuid4()),
        "execution_id": execution_id,
        "params": {}
    })
    return cmds


async def dispatcher() -> None:
    while True:
        await asyncio.sleep(0.2)
        async with state.lock:
            if not state.exec_queue or not state.agent_connections:
                continue

            # rotate agents
            agent_hash = state.round_robin[0]
            state.round_robin.rotate(-1)
            exec_id = state.exec_queue.popleft()
            execution = state.executions.get(exec_id)
            if not execution:
                continue

            ws = state.agent_connections.get(agent_hash)
            if not ws:
                state.exec_queue.append(exec_id)
                continue

            execution.account_hash = agent_hash
            execution.status = "running"
            task = state.tasks.get(execution.task_id)
            if not task:
                execution.status = "failed"
                execution.error = "Task missing"
                continue
            action = next((a for a in task.actions if a.type == execution.action_type), None)
            if not action:
                execution.status = "failed"
                execution.error = "Action missing"
                continue

            commands = await build_commands(exec_id, task.url, action)
            try:
                await ws.send_json({
                    "type": "command",
                    "execution_id": exec_id,
                    "commands": commands
                })
                state.log_execution(exec_id, f"sent to {agent_hash}")
            except Exception as exc:  # noqa: BLE001
                execution.status = "queued"
                execution.error = str(exc)
                state.exec_queue.append(exec_id)
                state.agent_connections.pop(agent_hash, None)
                try:
                    await ws.close()
                except Exception:
                    pass


@app.on_event("startup")
async def on_startup() -> None:
    asyncio.create_task(dispatcher())


# REST endpoints
@app.post("/api/accounts")
async def create_account(payload: CreateAccountRequest):
    async with state.lock:
        if payload.account_hash in state.accounts:
            return state.accounts[payload.account_hash]
        acc = Account(account_hash=payload.account_hash, nickname=payload.nickname)
        state.accounts[payload.account_hash] = acc
        return acc


@app.get("/api/accounts")
async def list_accounts():
    return list(state.accounts.values())


@app.post("/api/tasks")
async def create_task(payload: CreateTaskRequest):
    task_id = str(uuid.uuid4())
    task = Task(id=task_id, url=payload.url, actions=payload.actions, batch_size=payload.batch_size or 5)
    async with state.lock:
        state.tasks[task_id] = task
        # flatten into executions
        for action in payload.actions:
            for _ in range(action.count):
                exe_id = str(uuid.uuid4())
                exe = Execution(id=exe_id, task_id=task_id, action_type=action.type)
                state.executions[exe_id] = exe
                state.exec_queue.append(exe_id)
        return task


@app.get("/api/tasks")
async def list_tasks():
    return list(state.tasks.values())


@app.get("/api/tasks/{task_id}/executions")
async def task_executions(task_id: str):
    return [exe for exe in state.executions.values() if exe.task_id == task_id]


@app.get("/api/executions")
async def list_executions():
    return list(state.executions.values())


# WebSocket for agents
@app.websocket("/ws")
async def agent_ws(ws: WebSocket):
    account_hash = ws.query_params.get("account_hash")
    if not account_hash:
        await ws.close(code=4000)
        return

    await ws.accept()

    async with state.lock:
        # auto-create account if not present
        if account_hash not in state.accounts:
            state.accounts[account_hash] = Account(account_hash=account_hash)
        state.agent_connections[account_hash] = ws
        if account_hash not in state.round_robin:
            state.round_robin.append(account_hash)

    try:
        while True:
            msg = await ws.receive_json()
            msg_type = msg.get("type")
            if msg_type == "status":
                exe_id = msg.get("execution_id")
                status = msg.get("status")
                log = msg.get("log")
                error = msg.get("error")
                async with state.lock:
                    exe = state.executions.get(exe_id)
                    if exe:
                        exe.status = status or exe.status
                        exe.error = error
                        if log:
                            exe.logs = exe.logs + [log]
            elif msg_type == "heartbeat":
                # no-op for now
                pass
    except WebSocketDisconnect:
        pass
    finally:
        async with state.lock:
            state.agent_connections.pop(account_hash, None)
            try:
                state.round_robin.remove(account_hash)
            except ValueError:
                pass


@app.get("/")
async def root():
    return {"status": "ok", "accounts": len(state.accounts), "tasks": len(state.tasks), "queue": len(state.exec_queue)}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
