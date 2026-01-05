import { WebSocketServer, WebSocket } from 'ws';
import type { AgentCommand, AgentStatus, AgentHeartbeat } from '../../shared/types';
import { accountRepo } from './repositories/accountRepository';
import { executionRepo } from './repositories/executionRepository';

interface ConnectedAgent {
  ws: WebSocket;
  account_hash: string;
  account_id: string;
  last_heartbeat: Date;
}

export class WebSocketManager {
  private wss: WebSocketServer;
  private agents: Map<string, ConnectedAgent> = new Map();

  constructor(port: number) {
    this.wss = new WebSocketServer({ port });
    this.setupServer();
    console.log(`WebSocket server running on port ${port}`);
  }

  private setupServer(): void {
    this.wss.on('connection', (ws: WebSocket) => {
      console.log('New WebSocket connection');

      ws.on('message', (data: Buffer) => {
        try {
          const message = JSON.parse(data.toString());
          this.handleMessage(ws, message);
        } catch (error) {
          console.error('Failed to parse WebSocket message:', error);
        }
      });

      ws.on('close', () => {
        const agent = this.findAgentByWs(ws);
        if (agent) {
          console.log(`Agent disconnected: ${agent.account_hash}`);
          this.agents.delete(agent.account_hash);
        }
      });

      ws.on('error', (error) => {
        console.error('WebSocket error:', error);
      });
    });
  }

  private handleMessage(ws: WebSocket, message: any): void {
    const { type } = message;

    switch (type) {
      case 'auth':
        this.handleAuth(ws, message);
        break;
      case 'heartbeat':
        this.handleHeartbeat(message);
        break;
      case 'status':
        this.handleStatus(message);
        break;
      default:
        console.warn('Unknown message type:', type);
    }
  }

  private handleAuth(ws: WebSocket, message: any): void {
    const { account_hash } = message;

    const account = accountRepo.findByHash(account_hash);
    if (!account) {
      ws.send(JSON.stringify({ type: 'error', message: 'Invalid account_hash' }));
      ws.close();
      return;
    }

    this.agents.set(account_hash, {
      ws,
      account_hash,
      account_id: account.id,
      last_heartbeat: new Date()
    });

    accountRepo.updateLastActive(account.id);

    ws.send(JSON.stringify({ type: 'auth_success', account_id: account.id }));
    console.log(`Agent authenticated: ${account_hash}`);
  }

  private handleHeartbeat(message: AgentHeartbeat): void {
    const agent = this.agents.get(message.account_hash);
    if (!agent) return;

    agent.last_heartbeat = new Date();
    accountRepo.updateLastActive(agent.account_id);
  }

  private handleStatus(message: AgentStatus): void {
    const { execution_id, status, log, error } = message;

    executionRepo.updateStatus(execution_id, status, error);

    if (log) {
      executionRepo.addLog(execution_id, log);
    }

    console.log(`Execution ${execution_id}: ${status}`, error ? `Error: ${error}` : '');
  }

  sendCommand(account_hash: string, command: AgentCommand): boolean {
    const agent = this.agents.get(account_hash);
    if (!agent) {
      console.warn(`Agent not connected: ${account_hash}`);
      return false;
    }

    try {
      agent.ws.send(JSON.stringify({ type: 'command', ...command }));
      return true;
    } catch (error) {
      console.error(`Failed to send command to ${account_hash}:`, error);
      return false;
    }
  }

  isAgentConnected(account_hash: string): boolean {
    return this.agents.has(account_hash);
  }

  getConnectedAgents(): string[] {
    return Array.from(this.agents.keys());
  }

  private findAgentByWs(ws: WebSocket): ConnectedAgent | undefined {
    for (const agent of this.agents.values()) {
      if (agent.ws === ws) {
        return agent;
      }
    }
    return undefined;
  }
}
