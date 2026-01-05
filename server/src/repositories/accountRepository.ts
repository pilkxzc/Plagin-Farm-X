import db from '../database';
import { v4 as uuidv4 } from 'uuid';
import type { Account, AccountType, AccountStatus } from '../../shared/types';

export class AccountRepository {
  create(account_hash: string, type: AccountType, profile_path?: string): Account {
    const now = Date.now();
    const account: Account = {
      id: uuidv4(),
      account_hash,
      type,
      status: 'active',
      profile_path,
      created_at: new Date(now),
      updated_at: new Date(now)
    };

    const stmt = db.prepare(`
      INSERT INTO accounts (id, account_hash, type, status, profile_path, created_at, updated_at)
      VALUES (?, ?, ?, ?, ?, ?, ?)
    `);

    stmt.run(
      account.id,
      account.account_hash,
      account.type,
      account.status,
      account.profile_path || null,
      now,
      now
    );

    return account;
  }

  findByHash(account_hash: string): Account | null {
    const stmt = db.prepare('SELECT * FROM accounts WHERE account_hash = ?');
    const row = stmt.get(account_hash) as any;
    
    if (!row) return null;
    
    return this.rowToAccount(row);
  }

  findById(id: string): Account | null {
    const stmt = db.prepare('SELECT * FROM accounts WHERE id = ?');
    const row = stmt.get(id) as any;
    
    if (!row) return null;
    
    return this.rowToAccount(row);
  }

  findByStatus(status: AccountStatus): Account[] {
    const stmt = db.prepare('SELECT * FROM accounts WHERE status = ?');
    const rows = stmt.all(status) as any[];
    
    return rows.map(row => this.rowToAccount(row));
  }

  updateStatus(id: string, status: AccountStatus): void {
    const stmt = db.prepare('UPDATE accounts SET status = ?, updated_at = ? WHERE id = ?');
    stmt.run(status, Date.now(), id);
  }

  updateLastActive(id: string): void {
    const stmt = db.prepare('UPDATE accounts SET last_active = ?, updated_at = ? WHERE id = ?');
    const now = Date.now();
    stmt.run(now, now, id);
  }

  list(): Account[] {
    const stmt = db.prepare('SELECT * FROM accounts ORDER BY created_at DESC');
    const rows = stmt.all() as any[];
    
    return rows.map(row => this.rowToAccount(row));
  }

  private rowToAccount(row: any): Account {
    return {
      id: row.id,
      account_hash: row.account_hash,
      type: row.type as AccountType,
      status: row.status as AccountStatus,
      profile_path: row.profile_path,
      last_active: row.last_active ? new Date(row.last_active) : undefined,
      created_at: new Date(row.created_at),
      updated_at: new Date(row.updated_at)
    };
  }
}

export const accountRepo = new AccountRepository();
