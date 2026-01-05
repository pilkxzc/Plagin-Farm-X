import db from '../database';
import { v4 as uuidv4 } from 'uuid';
import type { TaskExecution, ActionType, ExecutionStatus } from '../../shared/types';

export class ExecutionRepository {
  create(task_id: string, account_id: string, action_type: ActionType): TaskExecution {
    const now = Date.now();
    const execution: TaskExecution = {
      id: uuidv4(),
      task_id,
      account_id,
      action_type,
      status: 'queued',
      logs: []
    };

    const stmt = db.prepare(`
      INSERT INTO task_executions (id, task_id, account_id, action_type, status, logs)
      VALUES (?, ?, ?, ?, ?, ?)
    `);

    stmt.run(
      execution.id,
      execution.task_id,
      execution.account_id,
      execution.action_type,
      execution.status,
      JSON.stringify(execution.logs)
    );

    return execution;
  }

  findById(id: string): TaskExecution | null {
    const stmt = db.prepare('SELECT * FROM task_executions WHERE id = ?');
    const row = stmt.get(id) as any;
    
    if (!row) return null;
    
    return this.rowToExecution(row);
  }

  findByTask(task_id: string): TaskExecution[] {
    const stmt = db.prepare('SELECT * FROM task_executions WHERE task_id = ?');
    const rows = stmt.all(task_id) as any[];
    
    return rows.map(row => this.rowToExecution(row));
  }

  findByAccount(account_id: string): TaskExecution[] {
    const stmt = db.prepare('SELECT * FROM task_executions WHERE account_id = ?');
    const rows = stmt.all(account_id) as any[];
    
    return rows.map(row => this.rowToExecution(row));
  }

  findByStatus(status: ExecutionStatus): TaskExecution[] {
    const stmt = db.prepare('SELECT * FROM task_executions WHERE status = ?');
    const rows = stmt.all(status) as any[];
    
    return rows.map(row => this.rowToExecution(row));
  }

  updateStatus(id: string, status: ExecutionStatus, error?: string): void {
    const now = Date.now();
    
    if (status === 'running') {
      const stmt = db.prepare('UPDATE task_executions SET status = ?, started_at = ? WHERE id = ?');
      stmt.run(status, now, id);
    } else if (status === 'success' || status === 'failed') {
      const stmt = db.prepare('UPDATE task_executions SET status = ?, completed_at = ?, error = ? WHERE id = ?');
      stmt.run(status, now, error || null, id);
    } else {
      const stmt = db.prepare('UPDATE task_executions SET status = ? WHERE id = ?');
      stmt.run(status, id);
    }
  }

  addLog(id: string, log: string): void {
    const execution = this.findById(id);
    if (!execution) return;

    const logs = [...execution.logs, `[${new Date().toISOString()}] ${log}`];
    const stmt = db.prepare('UPDATE task_executions SET logs = ? WHERE id = ?');
    stmt.run(JSON.stringify(logs), id);
  }

  private rowToExecution(row: any): TaskExecution {
    return {
      id: row.id,
      task_id: row.task_id,
      account_id: row.account_id,
      action_type: row.action_type as ActionType,
      status: row.status as ExecutionStatus,
      started_at: row.started_at ? new Date(row.started_at) : undefined,
      completed_at: row.completed_at ? new Date(row.completed_at) : undefined,
      error: row.error,
      logs: JSON.parse(row.logs)
    };
  }
}

export const executionRepo = new ExecutionRepository();
