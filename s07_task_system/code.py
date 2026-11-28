"""Track tasks and maintain reciprocal dependency links."""

from dataclasses import dataclass, field


@dataclass
class Task:
    id: str
    title: str
    status: str = "pending"
    blocks: set[str] = field(default_factory=set)
    blockedBy: set[str] = field(default_factory=set)


class TaskManager:
    def __init__(self):
        self.tasks: dict[str, Task] = {}

    def create(self, title: str) -> Task:
        task_id = str(len(self.tasks) + 1)
        task = Task(task_id, title)
        self.tasks[task_id] = task
        return task

    def update(self, task_id: str, *, status=None, add_blocks=()) -> Task:
        task = self.tasks[task_id]
        status = task.status if status is None else status
        if status not in ("pending", "in_progress", "completed"):
            raise ValueError(f"Unknown task status: {status}")
        targets = [self.tasks[target_id] for target_id in add_blocks]
        if status == "completed":
            for target_id in task.blocks:
                self.tasks[target_id].blockedBy.discard(task.id)
            for blocker_id in task.blockedBy:
                self.tasks[blocker_id].blocks.discard(task.id)
            task.blocks.clear()
            task.blockedBy.clear()
        else:
            for target in targets:
                if target.status != "completed" and self._reaches(target.id, task.id):
                    raise ValueError("Task dependencies cannot form a cycle.")
            for target in targets:
                if target.status != "completed":
                    task.blocks.add(target.id)
                    target.blockedBy.add(task.id)
        task.status = status
        return task

    def _reaches(self, start, destination):
        remaining = [start]
        seen = set()
        while remaining:
            current = remaining.pop()
            if current == destination:
                return True
            if current not in seen:
                seen.add(current)
                remaining.extend(self.tasks[current].blocks)
        return False


if __name__ == "__main__":
    manager = TaskManager()
    first = manager.create("Inspect repository")
    second = manager.create("Summarize architecture")
    manager.update(first.id, add_blocks=[second.id])
    print(f"Before completion: {second.blockedBy}")
    manager.update(first.id, status="completed")
    print(f"After completion: {second.blockedBy}")
