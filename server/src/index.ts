import 'dotenv/config';
import express from 'express';
import routes from './routes';
import { WebSocketManager } from './websocket';
import { TaskExecutor } from './executor';
import './database'; // Initialize database

const PORT = parseInt(process.env.PORT || '3000');
const WS_PORT = parseInt(process.env.WS_PORT || '3001');

const app = express();

app.use(express.json());
app.use('/api', routes);

// WebSocket Manager
const wsManager = new WebSocketManager(WS_PORT);

// Task Executor
const executor = new TaskExecutor(wsManager);
executor.startProcessing();

app.listen(PORT, () => {
  console.log(`HTTP server running on http://localhost:${PORT}`);
  console.log(`WebSocket server running on ws://localhost:${WS_PORT}`);
});
