"""PostgreSQL-backed LangGraph BaseCheckpointSaver using Django ORM."""

from collections.abc import Iterator, Sequence
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    get_checkpoint_id,
)

from agents.models import LangGraphCheckpoint, LangGraphCheckpointWrite


class DjangoPostgresCheckpointSaver(BaseCheckpointSaver[str]):
    """Durable LangGraph checkpoint saver persisted in PostgreSQL via Django ORM."""

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        configurable = config.get("configurable", {})
        thread_id = str(configurable.get("thread_id", ""))
        checkpoint_ns = str(configurable.get("checkpoint_ns", ""))
        checkpoint_id = get_checkpoint_id(config)

        qs = LangGraphCheckpoint.objects.filter(
            thread_id=thread_id, checkpoint_ns=checkpoint_ns
        )
        if checkpoint_id:
            record = qs.filter(checkpoint_id=checkpoint_id).first()
        else:
            record = qs.order_by("-created_at", "-id").first()

        if record is None:
            return None

        checkpoint = self.serde.loads_typed((record.checkpoint_type, bytes(record.checkpoint_data)))
        metadata = (
            self.serde.loads_typed((record.metadata_type, bytes(record.metadata_data)))
            if record.metadata_data
            else {}
        )

        writes_qs = LangGraphCheckpointWrite.objects.filter(
            thread_id=thread_id,
            checkpoint_ns=checkpoint_ns,
            checkpoint_id=record.checkpoint_id,
        ).order_by("idx")
        pending_writes = [
            (
                w.task_id,
                w.channel,
                self.serde.loads_typed((w.value_type, bytes(w.value_data))),
            )
            for w in writes_qs
        ]

        parent_config: RunnableConfig | None = None
        if record.parent_checkpoint_id:
            parent_config = {
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": record.parent_checkpoint_id,
                }
            }

        return CheckpointTuple(
            config={
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": record.checkpoint_id,
                }
            },
            checkpoint=checkpoint,
            metadata=metadata,
            parent_config=parent_config,
            pending_writes=pending_writes,
        )

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        if not config:
            return
        configurable = config.get("configurable", {})
        thread_id = str(configurable.get("thread_id", ""))
        checkpoint_ns = str(configurable.get("checkpoint_ns", ""))

        qs = LangGraphCheckpoint.objects.filter(
            thread_id=thread_id, checkpoint_ns=checkpoint_ns
        ).order_by("-created_at", "-id")
        if limit is not None:
            qs = qs[:limit]

        for record in qs:
            cp_tuple = self.get_tuple(
                {
                    "configurable": {
                        "thread_id": thread_id,
                        "checkpoint_ns": checkpoint_ns,
                        "checkpoint_id": record.checkpoint_id,
                    }
                }
            )
            if cp_tuple is not None:
                yield cp_tuple

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        configurable = config.get("configurable", {})
        thread_id = str(configurable["thread_id"])
        checkpoint_ns = str(configurable.get("checkpoint_ns", ""))
        checkpoint_id = str(checkpoint["id"])
        parent_id = configurable.get("checkpoint_id")

        cp_type, cp_bytes = self.serde.dumps_typed(checkpoint)
        meta_type, meta_bytes = self.serde.dumps_typed(metadata)

        LangGraphCheckpoint.objects.update_or_create(
            thread_id=thread_id,
            checkpoint_ns=checkpoint_ns,
            checkpoint_id=checkpoint_id,
            defaults={
                "parent_checkpoint_id": str(parent_id) if parent_id else None,
                "checkpoint_type": cp_type,
                "checkpoint_data": cp_bytes,
                "metadata_type": meta_type,
                "metadata_data": meta_bytes,
            },
        )
        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint_id,
            }
        }

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        configurable = config.get("configurable", {})
        thread_id = str(configurable["thread_id"])
        checkpoint_ns = str(configurable.get("checkpoint_ns", ""))
        checkpoint_id = str(configurable["checkpoint_id"])

        for idx, (channel, value) in enumerate(writes):
            val_type, val_bytes = self.serde.dumps_typed(value)
            LangGraphCheckpointWrite.objects.update_or_create(
                thread_id=thread_id,
                checkpoint_ns=checkpoint_ns,
                checkpoint_id=checkpoint_id,
                task_id=task_id,
                idx=idx,
                defaults={
                    "channel": str(channel),
                    "value_type": val_type,
                    "value_data": val_bytes,
                },
            )
