from __future__ import annotations

from collections.abc import Sequence

from src.core.artifacts import ArtifactManager
from src.core.config import AppConfig
from src.core.schemas import ImageTask, PipelineContext, PipelineStage


class SemanticRepairPipeline:
    def __init__(
        self,
        stages: Sequence[PipelineStage],
        config: AppConfig,
        domain: object,
        providers: dict[str, str],
    ) -> None:
        self._stages = list(stages)
        self._config = config
        self._domain = domain
        self._providers = providers

    def run(self, task: ImageTask) -> PipelineContext:
        stage_names = [stage.name for stage in self._stages]
        artifacts = ArtifactManager.create(
            output_root=task.output_root,
            task=task,
            stages=stage_names,
            providers=self._providers,
        )
        if artifacts.logger is None:
            raise RuntimeError("Artifact manager was created without a logger.")

        context = PipelineContext(
            task=task,
            config=self._config,
            domain=self._domain,
            artifacts=artifacts,
            logger=artifacts.logger,
        )

        for stage in self._stages:
            context.logger.start_stage(stage.name)
            try:
                stage.run(context)
            except Exception as exc:
                context.logger.error(stage.name, str(exc), error_type=type(exc).__name__)
                raise
            finally:
                context.logger.end_stage(stage.name)

        artifacts.write_summary(
            {
                "run_root": artifacts.run_root,
                "task": task,
                "final_image": context.data.get("final_image_path"),
                "rejected_image": context.data.get("rejected_image_path"),
                "selected_candidate": context.data.get("selected_candidate_id"),
                "selected_candidate_passed": context.data.get("selected_candidate_passed"),
                "validation": context.data.get("validation_summary"),
            }
        )
        return context
