import express from 'express';
import { accountRepo } from './repositories/accountRepository';
import { taskRepo } from './repositories/taskRepository';
import { executionRepo } from './repositories/executionRepository';
import type { AccountType, TaskAction } from '../../shared/types';

const router = express.Router();

// Health check
router.get('/health', (req, res) => {
  res.json({ status: 'ok' });
});

// Accounts
router.post('/accounts', (req, res) => {
  try {
    const { account_hash, type, profile_path } = req.body;
    
    if (!account_hash || !type) {
      return res.status(400).json({ error: 'Missing required fields' });
    }

    const existing = accountRepo.findByHash(account_hash);
    if (existing) {
      return res.status(409).json({ error: 'Account already exists' });
    }

    const account = accountRepo.create(account_hash, type as AccountType, profile_path);
    res.status(201).json(account);
  } catch (error) {
    console.error('Failed to create account:', error);
    res.status(500).json({ error: 'Internal server error' });
  }
});

router.get('/accounts', (req, res) => {
  try {
    const accounts = accountRepo.list();
    res.json(accounts);
  } catch (error) {
    console.error('Failed to list accounts:', error);
    res.status(500).json({ error: 'Internal server error' });
  }
});

router.get('/accounts/:id', (req, res) => {
  try {
    const account = accountRepo.findById(req.params.id);
    if (!account) {
      return res.status(404).json({ error: 'Account not found' });
    }
    res.json(account);
  } catch (error) {
    console.error('Failed to get account:', error);
    res.status(500).json({ error: 'Internal server error' });
  }
});

router.patch('/accounts/:id/status', (req, res) => {
  try {
    const { status } = req.body;
    
    if (!status) {
      return res.status(400).json({ error: 'Missing status' });
    }

    accountRepo.updateStatus(req.params.id, status);
    const account = accountRepo.findById(req.params.id);
    res.json(account);
  } catch (error) {
    console.error('Failed to update account status:', error);
    res.status(500).json({ error: 'Internal server error' });
  }
});

// Tasks
router.post('/tasks', (req, res) => {
  try {
    const { url, actions, batch_size } = req.body;
    
    if (!url || !actions || !Array.isArray(actions)) {
      return res.status(400).json({ error: 'Missing required fields' });
    }

    const task = taskRepo.create(url, actions as TaskAction[], batch_size || 10);
    res.status(201).json(task);
  } catch (error) {
    console.error('Failed to create task:', error);
    res.status(500).json({ error: 'Internal server error' });
  }
});

router.get('/tasks', (req, res) => {
  try {
    const tasks = taskRepo.list();
    res.json(tasks);
  } catch (error) {
    console.error('Failed to list tasks:', error);
    res.status(500).json({ error: 'Internal server error' });
  }
});

router.get('/tasks/:id', (req, res) => {
  try {
    const task = taskRepo.findById(req.params.id);
    if (!task) {
      return res.status(404).json({ error: 'Task not found' });
    }
    res.json(task);
  } catch (error) {
    console.error('Failed to get task:', error);
    res.status(500).json({ error: 'Internal server error' });
  }
});

router.get('/tasks/:id/executions', (req, res) => {
  try {
    const executions = executionRepo.findByTask(req.params.id);
    res.json(executions);
  } catch (error) {
    console.error('Failed to get task executions:', error);
    res.status(500).json({ error: 'Internal server error' });
  }
});

// Executions
router.get('/executions/:id', (req, res) => {
  try {
    const execution = executionRepo.findById(req.params.id);
    if (!execution) {
      return res.status(404).json({ error: 'Execution not found' });
    }
    res.json(execution);
  } catch (error) {
    console.error('Failed to get execution:', error);
    res.status(500).json({ error: 'Internal server error' });
  }
});

export default router;
