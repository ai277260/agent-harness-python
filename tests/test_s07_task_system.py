import pytest

from s07_task_system.code import TaskManager


def test_build_and_release_a_dependency_chain():
    manager = TaskManager()
    first = manager.create("Read")
    second = manager.create("Edit")
    third = manager.create("Verify")

    manager.update(first.id, add_blocks=[second.id])
    manager.update(second.id, add_blocks=[third.id])
    assert first.blocks == {second.id}
    assert second.blockedBy == {first.id}
    assert second.blocks == {third.id}
    assert third.blockedBy == {second.id}

    manager.update(first.id, status="completed")
    assert first.blocks == second.blockedBy == set()
    assert third.blockedBy == {second.id}

    manager.update(second.id, status="completed")
    assert second.blocks == third.blockedBy == set()


def test_completing_a_task_removes_only_its_own_block():
    manager = TaskManager()
    first, second, target = [manager.create(str(i)) for i in range(3)]
    manager.update(first.id, add_blocks=[target.id])
    manager.update(second.id, add_blocks=[target.id])
    manager.update(first.id, status="completed")
    assert target.blockedBy == {second.id}


def test_cycle_rejected_without_modifying_either_side():
    manager = TaskManager()
    first = manager.create("A")
    second = manager.create("B")
    manager.update(first.id, add_blocks=[second.id])
    with pytest.raises(ValueError, match="cycle"):
        manager.update(second.id, add_blocks=[first.id])
    assert first.blockedBy == second.blocks == set()
