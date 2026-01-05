export enum AccountType {
  NORMAL = 'normal',
  PLUS_PLUS = '++'
}

export enum AccountStatus {
  ACTIVE = 'active',
  LIMITED = 'limited',
  BANNED = 'banned',
  UNKNOWN = 'unknown'
}

export interface Account {
  id: string;
  account_hash: string;
  type: AccountType;
  status: AccountStatus;
  profile_path?: string;
  last_active?: Date;
  created_at: Date;
  updated_at: Date;
}

export enum ActionType {
  VIEW = 'VIEW',
  LIKE = 'LIKE',
  COMMENT = 'COMMENT'
}

export enum TaskStatus {
  PENDING = 'pending',
  IN_PROGRESS = 'in_progress',
  COMPLETED = 'completed',
  FAILED = 'failed',
  PAUSED = 'paused'
}

export interface TaskAction {
  type: ActionType;
  count: number;
  wait?: [number, number]; // min, max seconds
  selector?: string;
}

export interface Task {
  id: string;
  url: string;
  actions: TaskAction[];
  status: TaskStatus;
  batch_size: number;
  created_at: Date;
  updated_at: Date;
  completed_at?: Date;
}

export enum ExecutionStatus {
  QUEUED = 'queued',
  RUNNING = 'running',
  SUCCESS = 'success',
  FAILED = 'failed'
}

export interface TaskExecution {
  id: string;
  task_id: string;
  account_id: string;
  action_type: ActionType;
  status: ExecutionStatus;
  started_at?: Date;
  completed_at?: Date;
  error?: string;
  logs: string[];
}

export interface AgentCommand {
  command_id: string;
  execution_id: string;
  type: 'open_url' | 'wait' | 'click' | 'close';
  params: {
    url?: string;
    seconds?: number;
    selector?: string;
  };
}

export interface AgentStatus {
  execution_id: string;
  status: ExecutionStatus;
  log?: string;
  error?: string;
  timestamp: Date;
}

export interface AgentHeartbeat {
  account_hash: string;
  timestamp: Date;
  active_executions: string[];
}
