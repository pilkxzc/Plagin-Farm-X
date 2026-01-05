import db from '../database';
import { v4 as uuidv4 } from 'uuid';
import type { Task, TaskAction, TaskStatus } from '../../shared/types';

export class TaskRepository {
  create(url: string, actions: TaskAction[], batch_size: number = 10): Task {
    const now = Date.now();
    const task: Task = {
      id: uuidv4(),
      url,
      actions,
      status: 'pending',
      batch_size,
      created_at: new Date(now),
      updated_at: new Date(now)
    };

    const stmt = db.prepare(`
      INSERT INTO tasks (id, url, actions, status, batch_size, created_at, updated_at)
      VALUES (?, ?, ?, ?, ?, ?, ?)
    `);

    stmt.run(
      task.id,
      task.url,
      JSON.stringify(task.actions),
      task.status,
      task.batch_size,
      now,
      now
    );

    return task;
  }

  findById(id: string): Task | null {
    const stmt = db.prepare('SELECT * FROM tasks WHERE id = ?');
    const row = stmt.get(id) as any;
    
    if (!row) return null;
    
    return this.rowToTask(row);
  }

  findByStatus(status: TaskStatus): Task[] {
    const stmt = db.prepare('SELECT * FROM tasks WHERE status = ?');
    const rows = stmt.all(status) as any[];
    
    return rows.map(row => this.rowToTask(row));
  }

  updateStatus(id: string, status: TaskStatus): void {
    const now = Date.now();
    const stmt = db.prepare('UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?');
    stmt.run(status, now, id);
  }

  complete(id: string): void {
    const now = Date.now();
    const stmt = db.prepare('UPDATE tasks SET status = ?, completed_at = ?, updated_at = ? WHERE id = ?');
    stmt.run('completed', now, now, id);
  }

  list(): Task[] {
    const stmt = db.prepare('SELECT * FROM tasks ORDER BY created_at DESC');
    const rows = stmt.all() as any[];
    
    return rows.map(row => this.rowToTask(row));
  }

  private rowToTask(row: any): Task {
    return {
      id: row.id,
      url: row.url,
      actions: JSON.parse(row.actions),
      status: row.status as TaskStatus,
      batch_size: row.batch_size,
      created_at: new Date(row.created_at),
      updated_at: new Date(row.updated_at),
      completed_at: row.completed_at ? new Date(row.completed_at) : undefined
    };
  }
}

export const taskRepo = new TaskRepository();
