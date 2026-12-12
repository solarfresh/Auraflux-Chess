class Queue:
    CHESS = 'chess'
    AGENT = 'agent'


class AgentRequest:
    name = "handle_agent_request"
    queue = Queue.AGENT


class OrchestratorRequest:
    name = "handle_orchestrator_request"
    queue = Queue.AGENT


class EmbeddingRequest:
    name = "handle_embedding_request"
    queue = Queue.AGENT


class NodeActionRequest:
    name = "handle_node_action_request"
    queue = Queue.CHESS


class NodeActionPersistence:
    name = "handle_node_action_persistence"
    queue = Queue.CHESS


class ProcessConceptSynthesis:
    name = "process_concept_synthesis_task"
    queue = Queue.CHESS


class ProcessRepositoryChunk:
    name = "process_repository_chunk_task"
    queue = Queue.CHESS


class ProcessRepositoryFile:
    name = "process_repository_file_task"
    queue = Queue.CHESS


class ProcessTriplesExtractor:
    name = "process_triples_extractor_task"
    queue = Queue.CHESS


class ProcessVectorStorage:
    name = "process_vector_storage_task"
    queue = Queue.CHESS
