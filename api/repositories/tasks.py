import json
import logging

from auraflux_core.rag.filters.base import FilterPipeline
from auraflux_core.rag.filters.semantic_filter import (
    GroundedInEvidenceFilter, SemanticQualityFilter)
from auraflux_core.rag.filters.static_filter import StaticRuleFilter
from auraflux_core.rag.schemas.chunker import (ChunkAlignment, ChunkConcept,
                                               ChunkKeywords, StandardChunk)
from celery.exceptions import MaxRetriesExceededError
from core.celery_app import celery_app
from core.constants import ProcessStatus
from core.utils import create_serialized_data
from django.db import transaction
from messaging.constants import (AgentRequest, EmbeddingRequest,
                                 ProcessConceptSynthesis,
                                 ProcessRepositoryChunk, ProcessRepositoryFile,
                                 ProcessTriplesExtractor, ProcessVectorStorage)
from messaging.tasks import publish_event
from repositories.models import RepositoryFile
from repositories.serializers import ChunkDataSerializer
from repositories.utils import (decrement_pending_chunks, get_chunker,
                                get_parser_by_file_type,
                                mark_file_status, sync_chunk_to_opensearch)
from agents.exceptions import AgentConfigNotFoundError
from embeddings.exceptions import EmbeddingConfigNotFoundError
from services.agent_service import AgentConfigService
from services.embedding_service import EmbeddingConfigService
from services.semaphore import get_raw_redis_client
from services.storage import FileStorageService

logger = logging.getLogger(__name__)


@celery_app.task(name=ProcessConceptSynthesis.name, ignore_result=True)
def process_concept_synthesis_task(event_type: str, payload: dict):
    task_id = process_concept_synthesis_task.request.id
    file_id = payload.get('file_id')
    chunk_payload = payload.get('chunk_payload', None)
    agent_output = payload.get('agent_output', None)
    redis_client = get_raw_redis_client("default")

    if file_id is None:
        logger.error(f"Task {task_id} missing 'file_id' in payload: {payload}")
        return

    if chunk_payload is None:
        logger.error(f"Task {task_id} missing 'chunk_payload' in payload: {payload}")
        decrement_pending_chunks(file_id, redis_client)
        return

    if agent_output is None:
        logger.error(f"Task {task_id} missing 'agent_output' in payload: {payload}")
        decrement_pending_chunks(file_id, redis_client)
        return

    try:
        json_object = json.loads(agent_output)
        chunk = StandardChunk.model_validate_json(chunk_payload)
        chunk.alignment = ChunkAlignment(**json_object['alignment'])
        chunk.concept = ChunkConcept(**json_object['concept'])
    except Exception as e:
        logger.error(f"Task {task_id} failed to parse chunk or agent_output: {e}")
        decrement_pending_chunks(file_id, redis_client)
        return

    try:
        embedding_config = EmbeddingConfigService.get_embedding_config('default')
    except EmbeddingConfigNotFoundError as e:
        logger.error(f"Task {task_id} missing embedding configuration: {e}")
        decrement_pending_chunks(file_id, redis_client)
        return

    target_question = chunk.alignment.targetQuestion if chunk.alignment else ""
    concept_text = f"{chunk.concept.title} {chunk.concept.description}".strip() if chunk.concept else ""
    evidence_text = chunk.evidence.excerptText if chunk.evidence else ""

    # Input array ordered strictly for multi-vector mapping: [Question, Concept, Evidence]
    input_texts = [
        target_question,
        concept_text,
        evidence_text
    ]

    next_event_payload = {
        'file_id': file_id,
        'chunk_id': chunk.id,
        'chunk_payload': chunk.model_dump_json(),
    }

    embedding_payload = {
        "type": embedding_config.role,
        "config": {
            "model": embedding_config.model,
            "provider": embedding_config.provider,
            'parameters': embedding_config.parameters or {},
        },
        "payload": {
            'texts': input_texts,
            # TODO: is_premium is not implemented in the embedding service yet,
            # TODO: but we can pass it for future use.
            'use_batch': payload.get('is_premium', True),
        },
        'next_event_type': ProcessVectorStorage.name,
        'next_event_payload': next_event_payload,
        'next_event_queue': ProcessVectorStorage.queue,
    }

    publish_event.delay(
        event_type=EmbeddingRequest.name,
        payload=embedding_payload,
        queue=EmbeddingRequest.queue
    )


@celery_app.task(name=ProcessTriplesExtractor.name, ignore_result=True)
def process_triples_extractor_task(event_type: str, payload: dict):
    """
    Applies ExtractKeywordsAgent output (tags + triples) to chunk.keywords,
    runs semantic filtering, and dispatches SynthesizeConceptAgent.
    Triple extraction and rule checking are already handled inside ExtractKeywordsAgent.
    """
    task_id = process_triples_extractor_task.request.id
    file_id = payload.get('file_id')
    chunk_payload = payload.get('chunk_payload')
    agent_output = payload.get('agent_output', None)
    redis_client = get_raw_redis_client("default")

    if file_id is None:
        logger.error(f"Task {task_id} missing 'file_id' in payload: {payload}")
        return

    if chunk_payload is None:
        logger.error(f"Task {task_id} missing 'chunk_payload' in payload: {payload}")
        decrement_pending_chunks(file_id, redis_client)
        return

    if agent_output is None:
        logger.error(f"Task {task_id} missing 'agent_output' in payload: {payload}")
        decrement_pending_chunks(file_id, redis_client)
        return

    try:
        json_object = json.loads(agent_output) if isinstance(agent_output, str) else agent_output
        chunk = StandardChunk.model_validate_json(chunk_payload)
        chunk.keywords = ChunkKeywords(**json_object)
    except Exception as e:
        logger.error(f"Task {task_id} failed to parse chunk or agent_output: {e}")
        decrement_pending_chunks(file_id, redis_client)
        return

    semantic_filter_pipeline = FilterPipeline()
    semantic_filter_pipeline.add_filter(GroundedInEvidenceFilter())
    semantic_filter_pipeline.add_filter(SemanticQualityFilter())

    if not semantic_filter_pipeline.process_item(chunk):
        decrement_pending_chunks(file_id, redis_client)
        return

    try:
        agent_config = AgentConfigService.get_agent_config('SynthesizeConceptAgent')
    except AgentConfigNotFoundError as e:
        logger.error(f"Task {task_id} missing agent configuration: {e}")
        decrement_pending_chunks(file_id, redis_client)
        return

    payload = {
        "type": agent_config.role,
        "config": {
            "model": agent_config.model,
            "provider": agent_config.provider,
            "lang": agent_config.lang
        },
        "payload": {
            "excerpt_text": chunk.evidence.excerptText,
        },
        "next_event_type": ProcessConceptSynthesis.name,
        "next_event_payload": {
            'file_id': file_id,
            'chunk_payload': chunk.model_dump_json()
        },
        "next_event_queue": ProcessConceptSynthesis.queue
    }

    publish_event.delay(
        event_type=AgentRequest.name,
        payload=payload,
        queue=AgentRequest.queue
    )


@celery_app.task(name=ProcessVectorStorage.name, ignore_result=True)
def process_vector_storage_task(event_type: str, payload: dict):
    task_id = process_vector_storage_task.request.id
    file_id = payload.get('file_id')
    chunk_payload = payload.get('chunk_payload', None)
    embedding_output = payload.get('embedding_output', [])
    redis_client = get_raw_redis_client("default")

    if file_id is None:
        logger.error(f"Task {task_id} missing 'file_id' in payload: {payload}")
        return

    if chunk_payload is None:
        logger.error(f"Task {task_id} missing 'chunk_payload' in payload: {payload}")
        decrement_pending_chunks(file_id, redis_client)
        return

    if not isinstance(embedding_output, list) or len(embedding_output) < 3:
        logger.error(f"Task {task_id} received incomplete embedding_output: {embedding_output}")
        decrement_pending_chunks(file_id, redis_client)
        return

    question_vector = embedding_output[0]
    concept_vector = embedding_output[1]
    evidence_vector = embedding_output[2]

    try:
        chunk = StandardChunk.model_validate_json(chunk_payload)
        chunk_data = chunk.model_dump(
            mode="json",
            exclude={'id', 'fileId'}
        )
        chunk_data['fileId'] = file_id
    except Exception as e:
        logger.error(f"Task {task_id} failed to parse StandardChunk payload: {e}")
        decrement_pending_chunks(file_id, redis_client)
        return

    try:
        with transaction.atomic():
            created_data = create_serialized_data(
                chunk_data,
                ChunkDataSerializer
            )
            chunk_id = str(created_data.get('id', ''))

        sync_chunk_to_opensearch(
            file_id=file_id,
            chunk_id=chunk_id,
            chunk_data=chunk_data,
            question_vector=question_vector,
            concept_vector=concept_vector,
            evidence_vector=evidence_vector,
        )

        decrement_pending_chunks(file_id, redis_client)

    except Exception as e:
        logger.error(f"Task {task_id} failed during vector storage processing: {str(e)}", exc_info=True)
        decrement_pending_chunks(file_id, redis_client)
        return


@celery_app.task(name=ProcessRepositoryChunk.name, ignore_result=True)
def process_repository_chunk_task(event_type: str, payload: dict):
    task_id = process_repository_chunk_task.request.id
    file_id = payload.get('file_id')
    chunk_payload = payload.get('chunk_payload')
    redis_client = get_raw_redis_client("default")

    if file_id is None:
        logger.error(f"Task {task_id} missing 'file_id' in payload: {payload}")
        return

    if chunk_payload is None:
        logger.error(f"Task {task_id} missing 'chunk_payload' in payload: {payload}")
        decrement_pending_chunks(file_id, redis_client)
        return

    try:
        StandardChunk.model_validate_json(chunk_payload)
    except Exception as e:
        logger.error(f"Task {task_id} failed to parse StandardChunk payload: {e}")
        decrement_pending_chunks(file_id, redis_client)
        return

    try:
        agent_config = AgentConfigService.get_agent_config('ExtractKeywordsAgent')
    except AgentConfigNotFoundError as e:
        logger.error(f"Task {task_id} missing agent configuration: {e}")
        decrement_pending_chunks(file_id, redis_client)
        return

    payload = {
        "type": agent_config.role,
        "config": {
            "model": agent_config.model,
            "provider": agent_config.provider,
            "lang": agent_config.lang
        },
        "payload": {
            "excerpt_text": StandardChunk.model_validate_json(chunk_payload).evidence.excerptText,
        },
        "next_event_type": ProcessTriplesExtractor.name,
        "next_event_payload": {
            'file_id': file_id,
            'chunk_payload': chunk_payload
        },
        "next_event_queue": ProcessTriplesExtractor.queue
    }

    publish_event.delay(
        event_type=AgentRequest.name,
        payload=payload,
        queue=AgentRequest.queue
    )


@celery_app.task(
    name=ProcessRepositoryFile.name,
    ignore_result=True,
    bind=True,
    max_retries=3
)
def process_repository_file_task(self, event_type: str, payload: dict):
    """
    Background Celery task to parse, chunk, and dispatch repository file tasks.
    """
    task_id = self.request.id
    file_id = payload.get('file_id')
    static_rule_filter = StaticRuleFilter()

    if file_id is None:
        logger.error(f"Task {task_id} missing 'file_id' in payload: {payload}")
        return

    logger.info(f"Received task {task_id} to process file with ID: {file_id}")

    try:
        file_record = RepositoryFile.objects.get(id=file_id)
        mark_file_status(file_id, ProcessStatus.PROCESSING)

        if not file_record.file_path:
            raise ValueError(f"RepositoryFile {file_id} has no file path")

        logger.info(f"Starting background processing for file: {file_record.file_name} (ID: {file_id})")

        storage_service = FileStorageService()
        file_bytes = storage_service.read_file_bytes(file_record.file_path)
        parser = get_parser_by_file_type(file_record.file_type)
        sections = parser.safe_parse(
            file_input=file_bytes,
            filename=file_record.file_name
        )

        logger.info(f"Successfully parsed {len(sections)} sections from {file_record.file_name}")

        chunker = get_chunker()
        chunks = chunker.chunk_sections(sections)
        logger.info(f"Generated {len(chunks)} chunks for file: {file_record.file_name}")

        if not chunks:
            logger.warning(f"File {file_id} generated 0 chunks. Marking as SUCCESS directly.")
            mark_file_status(file_id, ProcessStatus.SUCCESS)
            return

        redis_client = get_raw_redis_client("default")
        redis_client.set(f"file:{file_id}:pending_chunks", len(chunks))

        for chunk in chunks:
            if not static_rule_filter.passes(chunk):
                decrement_pending_chunks(file_id, redis_client)
                continue

            publish_event.delay(
                event_type=ProcessRepositoryChunk.name,
                payload={
                    'file_id': file_id,
                    'chunk_payload': chunk.model_dump_json()
                },
                queue=ProcessRepositoryChunk.queue
            )

        logger.info(f"File {file_id} split into {len(chunks)} chunks and dispatched successfully.")

    except RepositoryFile.DoesNotExist:
        logger.error(f"RepositoryFile with ID {file_id} not found.")
        mark_file_status(file_id, ProcessStatus.ERROR)

    except ValueError as val_err:
        logger.error(f"Validation error for file {file_id}: {val_err}")
        mark_file_status(file_id, ProcessStatus.ERROR)

    except Exception as exc:
        logger.error(f"Error processing file {file_id}: {exc}", exc_info=True)
        try:
            raise self.retry(exc=exc, countdown=60)
        except MaxRetriesExceededError:
            logger.error(f"Max retries exceeded for processing file {file_id}.")
            mark_file_status(file_id, ProcessStatus.ERROR)
