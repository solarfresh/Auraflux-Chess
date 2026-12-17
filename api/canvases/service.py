import uuid

from django.db import transaction

from .constants import HandlePosition, HandleType
from .models import Canvas, Edge, Node, NodeHandle


class CanvasGraphImportError(Exception):
    """Raised when a validated graph import payload cannot be persisted."""


class CanvasGraphImportService:
    """Persist a validated canvas graph import payload.

    Complex multi-step logic lives in a service class (a single standalone
    function would go in utils instead): canvas lookup, exact-duplicate
    dedupe, temp_id remapping, existing-node update, edge creation with
    handle validation/defaulting, all in one transaction. Input is the
    validated_data of CanvasGraphImportSerializer, which only validates
    fields.
    """

    def _get_canvas(self, canvas_id):
        try:
            return Canvas.objects.get(id=canvas_id)
        except Canvas.DoesNotExist:
            raise CanvasGraphImportError(f"Canvas {canvas_id} not found.")

    def _create_nodes(self, canvas, nodes_data):
        created_nodes_map = {}
        nodes_to_create = []
        temp_ids = []

        # Check if any nodes have explicit IDs provided or already exist in the canvas
        existing_nodes_map = {}
        incoming_node_ids = []
        for n_data in nodes_data:
            node_id = n_data.get('id')
            if node_id:
                try:
                    incoming_node_ids.append(uuid.UUID(str(node_id)))
                except (ValueError, TypeError):
                    pass

        if incoming_node_ids:
            existing_qs = Node.objects.filter(canvas=canvas, id__in=incoming_node_ids)
            for node in existing_qs:
                existing_nodes_map[str(node.id)] = node

        # Exact-duplicate check (US-027): same canvas, label, content and type.
        # A hit reuses the existing node without overwriting it, so edges
        # referencing the temp_id attach to the existing node.
        exact_duplicates_map = {}
        for node in Node.objects.filter(canvas=canvas).only(
                "id", "label", "content", "node_type", "canvas"
            ):
            exact_duplicates_map.setdefault(
                (node.label, node.content or '', node.node_type), node
            )

        persisted_nodes = []
        pending_aliases = []
        for index, n_data in enumerate(nodes_data):
            temp_id = n_data.pop('temp_id', None) or str(index)
            node_id = n_data.get('id')

            position = n_data.pop('position')
            n_data['pos_x'] = position['x']
            n_data['pos_y'] = position['y']

            duplicate_key = (n_data.get('label'), n_data.get('content') or '', n_data.get('node_type'))
            duplicate = exact_duplicates_map.get(duplicate_key)
            if isinstance(duplicate, str):
                # Duplicate of a node queued earlier in this batch.
                pending_aliases.append((str(temp_id), duplicate))
                if node_id:
                    pending_aliases.append((str(node_id), duplicate))
            elif duplicate is not None and not (node_id and str(node_id) == str(duplicate.id)):
                created_nodes_map[str(temp_id)] = duplicate
                if node_id:
                    created_nodes_map[str(node_id)] = duplicate
            elif node_id and str(node_id) in existing_nodes_map:
                # Node already exists, update it or use existing instance
                existing_node = existing_nodes_map[str(node_id)]
                for key, val in n_data.items():
                    if key != 'id':
                        setattr(existing_node, key, val)
                existing_node.save()
                persisted_nodes.append(existing_node)
                created_nodes_map[str(temp_id)] = existing_node
                created_nodes_map[str(node_id)] = existing_node
            else:
                nodes_to_create.append(Node(canvas=canvas, **n_data))
                temp_ids.append((temp_id, node_id))
                exact_duplicates_map.setdefault(duplicate_key, str(temp_id))

        if nodes_to_create:
            new_persisted = Node.objects.bulk_create(nodes_to_create)
            handles_to_create = []
            for node in new_persisted:
                for handle_type in HandleType:
                    for position in HandlePosition:
                        handles_to_create.append(
                            NodeHandle(
                                node=node,
                                handle_type=handle_type,
                                position=position
                            )
                        )
            NodeHandle.objects.bulk_create(handles_to_create)

            for (temp_id, node_id), node in zip(temp_ids, new_persisted):
                created_nodes_map[str(temp_id)] = node
                persisted_nodes.append(node)
                exact_duplicates_map.setdefault(
                    (node.label, node.content or '', node.node_type), node
                )
                if node_id:
                    created_nodes_map[str(node_id)] = node

        for alias, target_temp_id in pending_aliases:
            if target_temp_id in created_nodes_map:
                created_nodes_map[alias] = created_nodes_map[target_temp_id]

        return created_nodes_map, persisted_nodes

    def _create_edges(self, canvas, edges_data, created_nodes_map):
        if not edges_data:
            return []

        # Collect node IDs that need to be fetched (existing nodes not in created_nodes_map)
        missing_node_ids = set()
        for e_data in edges_data:
            source_ref = str(e_data.get('source'))
            target_ref = str(e_data.get('target'))
            if source_ref not in created_nodes_map:
                try:
                    missing_node_ids.add(uuid.UUID(source_ref))
                except (ValueError, TypeError):
                    raise CanvasGraphImportError(f"Edge source reference '{source_ref}' is not a valid UUID or created node reference.")
            if target_ref not in created_nodes_map:
                try:
                    missing_node_ids.add(uuid.UUID(target_ref))
                except (ValueError, TypeError):
                    raise CanvasGraphImportError(f"Edge target reference '{target_ref}' is not a valid UUID or created node reference.")

        existing_nodes_map = {}
        if missing_node_ids:
            nodes_qs = Node.objects.filter(canvas=canvas, id__in=missing_node_ids)
            for node in nodes_qs:
                existing_nodes_map[str(node.id)] = node

            for node_id in missing_node_ids:
                if str(node_id) not in existing_nodes_map:
                    raise CanvasGraphImportError(f"Edge node reference '{node_id}' not found in created nodes or existing canvas nodes.")

        # Collect all nodes involved to prefetch their handles in batch
        all_nodes = list(created_nodes_map.values()) + list(existing_nodes_map.values())
        handles_qs = NodeHandle.objects.filter(node__in=all_nodes)

        # Map node.id -> list of handles
        node_handles_map = {}
        for handle in handles_qs:
            node_id = getattr(handle, 'node_id', None) or (handle.node.id if handle.node else None)
            if node_id:
                node_handles_map.setdefault(node_id, []).append(handle)

        edges_to_create = []
        for e_data in edges_data:
            source_ref = str(e_data.get('source'))
            target_ref = str(e_data.get('target'))

            source_node = created_nodes_map.get(source_ref) or existing_nodes_map.get(source_ref)
            target_node = created_nodes_map.get(target_ref) or existing_nodes_map.get(target_ref)

            if not source_node or not target_node:
                raise CanvasGraphImportError("Edge source or target node could not be resolved.")

            if source_node.canvas_id != canvas.id or target_node.canvas_id != canvas.id:
                raise CanvasGraphImportError("Edge source or target does not belong to the target canvas.")

            if source_node.id == target_node.id:
                # Duplicate remapping collapsed the edge into a self-loop.
                continue

            source_handles = node_handles_map.get(source_node.id, [])
            target_handles = node_handles_map.get(target_node.id, [])

            # Validate or default source_handle
            source_handle_id = e_data.get('source_handle')
            if source_handle_id:
                try:
                    handle_uuid = uuid.UUID(str(source_handle_id))
                except (ValueError, TypeError):
                    raise CanvasGraphImportError(f"Edge source_handle '{source_handle_id}' is not a valid UUID.")
                handle_obj = next((h for h in source_handles if h.id == handle_uuid), None)
                if not handle_obj:
                    raise CanvasGraphImportError(f"Edge source_handle '{source_handle_id}' does not belong to source node '{source_node.id}'.")
                e_data['source_handle'] = str(handle_obj.id)
            else:
                handle_obj = next((h for h in source_handles if h.handle_type == HandleType.SOURCE), None)
                if not handle_obj:
                    handle_obj = next((h for h in source_handles if h.position == HandlePosition.RIGHT), None)
                e_data['source_handle'] = str(handle_obj.id) if handle_obj else None

            # Validate or default target_handle
            target_handle_id = e_data.get('target_handle')
            if target_handle_id:
                try:
                    handle_uuid = uuid.UUID(str(target_handle_id))
                except (ValueError, TypeError):
                    raise CanvasGraphImportError(f"Edge target_handle '{target_handle_id}' is not a valid UUID.")
                handle_obj = next((h for h in target_handles if h.id == handle_uuid), None)
                if not handle_obj:
                    raise CanvasGraphImportError(f"Edge target_handle '{target_handle_id}' does not belong to target node '{target_node.id}'.")
                e_data['target_handle'] = str(handle_obj.id)
            else:
                handle_obj = next((h for h in target_handles if h.handle_type == HandleType.TARGET), None)
                if not handle_obj:
                    handle_obj = next((h for h in target_handles if h.position == HandlePosition.LEFT), None)
                e_data['target_handle'] = str(handle_obj.id) if handle_obj else None

            e_data['canvas'] = canvas
            e_data['source'] = source_node
            e_data['target'] = target_node

            edges_to_create.append(Edge(**e_data))

        return Edge.objects.bulk_create(edges_to_create)

    def import_graph(self, validated_data):
        canvas = self._get_canvas(validated_data['canvas_id'])
        nodes_data = validated_data['nodes']
        edges_data = validated_data.get('edges', [])

        with transaction.atomic():
            created_nodes_map, persisted_nodes = self._create_nodes(canvas, nodes_data)
            persisted_edges = self._create_edges(canvas, edges_data, created_nodes_map)

        return {
            "canvas": canvas,
            "persisted_nodes": persisted_nodes,
            "persisted_edges": persisted_edges
        }
