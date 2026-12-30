import { ApiError } from './api';
import type { WorkbenchTask } from './types';

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return 'Something went wrong.';
}

export function splitCsv(value: string): string[] {
  return value
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean);
}

export function taskRef(task: WorkbenchTask): string {
  return task.ref || `${task.suite || 'custom'}:${task.id}`;
}

export function pickDefaultTask(tasks: WorkbenchTask[]): WorkbenchTask | undefined {
  return tasks.find((task) => task.tier_tags.includes('smoke')) || tasks[0];
}
