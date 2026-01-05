import type { Task, TaskAction, AgentCommand } from '../../shared/types';
import { taskRepo } from './repositories/taskRepository';
import { accountRepo } from './repositories/accountRepository';
import { executionRepo } from './repositories/executionRepository';
import { WebSocketManager } from './websocket';
import { v4 as uuidv4 } from 'uuid';

export class TaskExecutor {
  private wsManager: WebSocketManager;
  private processingTasks: Set<string> = new Set();

  constructor(wsManager: WebSocketManager) {
    this.wsManager = wsManager;
  }

  async executeTask(task: Task): Promise<void> {
    if (this.processingTasks.has(task.id)) {
      console.log(`Task ${task.id} is already being processed`);
      return;
    }

    this.processingTasks.add(task.id);
    taskRepo.updateStatus(task.id, 'in_progress');

    try {
      // Get active accounts
      const accounts = accountRepo.findByStatus('active');
      
      if (accounts.length === 0) {
        throw new Error('No active accounts available');
      }

      // Calculate total executions needed
      const totalExecutions = task.actions.reduce((sum, action) => sum + action.count, 0);
      
      // Create execution plan
      const executions: Array<{ account_id: string; action: TaskAction }> = [];
      let accountIndex = 0;

      for (const action of task.actions) {
        for (let i = 0; i < action.count; i++) {
          const account = accounts[accountIndex % accounts.length];
          executions.push({
            account_id: account.id,
            action
          });
          accountIndex++;
        }
      }

      // Create execution records
      const executionRecords = executions.map(exec => 
        executionRepo.create(task.id, exec.account_id, exec.action.type)
      );

      // Execute in batches
      await this.executeBatches(task, executionRecords, executions);

      taskRepo.complete(task.id);
      console.log(`Task ${task.id} completed`);
    } catch (error) {
      console.error(`Task ${task.id} failed:`, error);
      taskRepo.updateStatus(task.id, 'failed');
    } finally {
      this.processingTasks.delete(task.id);
    }
  }

  private async executeBatches(
    task: Task,
    executionRecords: any[],
    executions: Array<{ account_id: string; action: TaskAction }>
  ): Promise<void> {
    const batchSize = task.batch_size;

    for (let i = 0; i < executions.length; i += batchSize) {
      const batch = executions.slice(i, i + batchSize);
      const batchRecords = executionRecords.slice(i, i + batchSize);

      console.log(`Executing batch ${i / batchSize + 1} of ${Math.ceil(executions.length / batchSize)}`);

      await Promise.all(
        batch.map((exec, idx) => 
          this.executeOne(task, batchRecords[idx], exec.account_id, exec.action)
        )
      );

      // Wait between batches
      if (i + batchSize < executions.length) {
        await this.sleep(2000);
      }
    }
  }

  private async executeOne(
    task: Task,
    execution: any,
    account_id: string,
    action: TaskAction
  ): Promise<void> {
    const account = accountRepo.findById(account_id);
    if (!account) {
      executionRepo.updateStatus(execution.id, 'failed', 'Account not found');
      return;
    }

    if (!this.wsManager.isAgentConnected(account.account_hash)) {
      executionRepo.updateStatus(execution.id, 'failed', 'Agent not connected');
      return;
    }

    // Send commands to agent
    const commands = this.buildCommands(execution.id, task.url, action);
    
    for (const command of commands) {
      const sent = this.wsManager.sendCommand(account.account_hash, command);
      if (!sent) {
        executionRepo.updateStatus(execution.id, 'failed', 'Failed to send command');
        return;
      }
    }

    executionRepo.updateStatus(execution.id, 'running');
  }

  private buildCommands(execution_id: string, url: string, action: TaskAction): AgentCommand[] {
    const commands: AgentCommand[] = [];

    // Open URL
    commands.push({
      command_id: uuidv4(),
      execution_id,
      type: 'open_url',
      params: { url }
    });

    // Wait if specified
    if (action.wait) {
      const [min, max] = action.wait;
      const seconds = Math.floor(Math.random() * (max - min + 1)) + min;
      commands.push({
        command_id: uuidv4(),
        execution_id,
        type: 'wait',
        params: { seconds }
      });
    }

    // Click if needed (for LIKE, COMMENT)
    if (action.type === 'LIKE' || action.type === 'COMMENT') {
      commands.push({
        command_id: uuidv4(),
        execution_id,
        type: 'click',
        params: { selector: action.selector || '[data-testid="like"]' }
      });
    }

    // Close tab
    commands.push({
      command_id: uuidv4(),
      execution_id,
      type: 'close',
      params: {}
    });

    return commands;
  }

  private sleep(ms: number): Promise<void> {
    return new Promise(resolve => setTimeout(resolve, ms));
  }

  startProcessing(): void {
    setInterval(() => {
      this.processPendingTasks();
    }, 5000);
  }

  private async processPendingTasks(): Promise<void> {
    const pendingTasks = taskRepo.findByStatus('pending');
    
    for (const task of pendingTasks) {
      if (!this.processingTasks.has(task.id)) {
        this.executeTask(task).catch(console.error);
      }
    }
  }
}
