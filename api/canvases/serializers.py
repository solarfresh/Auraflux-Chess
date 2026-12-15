from rest_framework import serializers
from django.db import transaction
import uuid

from .constants import HandlePosition, HandleType
from .models import Canvas, Edge, Node, NodeHandle


class BatchNodePositionUpdateSerializer(serializers.Serializer):
    nodes = serializers.ListField(
        child=serializers.DictField()
    )

    def validate_nodes(self, value):
        for node in value:
            if 'id' not in node or 'position' not in node:
                raise serializers.ValidationError("Each node must have 'id' and 'position'.")
            if 'x' not in node['position'] or 'y' not in node['position']:
                raise serializers.ValidationError("Position must contain 'x' and 'y'.")
            try:
                float(node['position']['x'])
                float(node['position']['y'])
            except (ValueError, TypeError):
                raise serializers.ValidationError("Position 'x' and 'y' must be numbers.")
        return value


class NodeHandleSerializer(serializers.ModelSerializer):
    type = serializers.CharField(source='handle_type')

    class Meta:
        model = NodeHandle
        fields = ['id', 'type', 'position']


class NodeSerializer(serializers.ModelSerializer):
    position = serializers.SerializerMethodField()
    type = serializers.CharField(source='node_type')
    sourceRef = serializers.JSONField(source='source_ref', required=False, allow_null=True)
    handles = NodeHandleSerializer(many=True, read_only=True)

    class Meta:
        model = Node
        fields = ['id', 'label', 'type', 'content', 'position', 'sourceRef', 'status', 'rationale', 'handles']

    def get_position(self, obj):
        return {'x': obj.pos_x, 'y': obj.pos_y}


class NodeCreateSerializer(serializers.ModelSerializer):
    type = serializers.CharField(source='node_type')
    sourceRef = serializers.JSONField(source='source_ref', required=False, allow_null=True)
    position = serializers.DictField(write_only=True)
    temp_id = serializers.CharField(required=False, allow_blank=True, allow_null=True, write_only=True)

    class Meta:
        model = Node
        fields = ['label', 'type', 'position', 'content', 'sourceRef', 'status', 'rationale', 'temp_id']

    def create(self, validated_data):
        position = validated_data.pop('position')
        validated_data.pop('temp_id', None)
        validated_data['pos_x'] = position['x']
        validated_data['pos_y'] = position['y']
        node = super().create(validated_data)
        for handle_type in HandleType:
            for position in HandlePosition:
                NodeHandle.objects.create(
                    node=node,
                    handle_type=handle_type,
                    position=position
                )

        return node


class NodeUpdateSerializer(serializers.ModelSerializer):
    type = serializers.CharField(source='node_type')
    sourceRef = serializers.JSONField(source='source_ref', required=False, allow_null=True)

    class Meta:
        model = Node
        fields = ['label', 'type', 'content', 'sourceRef', 'status', 'rationale']
        extra_kwargs = {
            'label': {'required': False, 'allow_blank': False},
            'type': {'required': False, 'allow_blank': False},
            'content': {'required': False, 'allow_blank': True, 'allow_null': True},
            'sourceRef': {'required': False, 'allow_null': True},
            'status': {'required': False, 'allow_blank': False},
            'rationale': {'required': False, 'allow_blank': True, 'allow_null': True},
        }


class EdgeCreateSerializer(serializers.ModelSerializer):
    type = serializers.CharField(source='edge_type')
    source = serializers.PrimaryKeyRelatedField(queryset=Node.objects.all())
    target = serializers.PrimaryKeyRelatedField(queryset=Node.objects.all())
    sourceHandle = serializers.CharField(source='source_handle', required=False, allow_blank=True, allow_null=True)
    targetHandle = serializers.CharField(source='target_handle', required=False, allow_blank=True, allow_null=True)

    class Meta:
        model = Edge
        fields = ['source', 'target', 'type', 'weight', 'status', 'label', 'evidence', 'rationale', 'metadata', 'sourceHandle', 'targetHandle']


class ImportEdgeCreateSerializer(serializers.ModelSerializer):
    type = serializers.CharField(source='edge_type')
    source = serializers.CharField()
    target = serializers.CharField()
    sourceHandle = serializers.CharField(source='source_handle', required=False, allow_blank=True, allow_null=True)
    targetHandle = serializers.CharField(source='target_handle', required=False, allow_blank=True, allow_null=True)

    class Meta:
        model = Edge
        fields = ['source', 'target', 'type', 'weight', 'status', 'label', 'evidence', 'rationale', 'metadata', 'sourceHandle', 'targetHandle']

    def validate(self, data):
        if not isinstance(data.get('source'), str) or not isinstance(data.get('target'), str):
            raise serializers.ValidationError("Source and target must be string references (temp_ids).")
        return data


class EdgeSerializer(serializers.ModelSerializer):
    type = serializers.CharField(source='edge_type')
    source = serializers.CharField(source='source.id')
    target = serializers.CharField(source='target.id')
    sourceHandle = serializers.CharField(source='source_handle', allow_blank=True, allow_null=True)
    targetHandle = serializers.CharField(source='target_handle', allow_blank=True, allow_null=True)

    class Meta:
        model = Edge
        fields = ['id', 'source', 'target', 'label', 'type', 'weight', 'status', 'evidence', 'rationale', 'metadata', 'sourceHandle', 'targetHandle']


class EdgeUpdateSerializer(serializers.ModelSerializer):
    source = serializers.PrimaryKeyRelatedField(queryset=Node.objects.all(), required=False)
    target = serializers.PrimaryKeyRelatedField(queryset=Node.objects.all(), required=False)
    sourceHandle = serializers.CharField(source='source_handle', required=False, allow_blank=True, allow_null=True)
    targetHandle = serializers.CharField(source='target_handle', required=False, allow_blank=True, allow_null=True)

    class Meta:
        model = Edge
        fields = ['source', 'target', 'label', 'weight', 'status', 'evidence', 'rationale', 'metadata', 'sourceHandle', 'targetHandle']
        extra_kwargs = {
            'label': {'required': False, 'allow_blank': True, 'allow_null': True},
            'weight': {'required': False},
            'status': {'required': False, 'allow_blank': False},
            'evidence': {'required': False, 'allow_blank': True, 'allow_null': True},
            'rationale': {'required': False, 'allow_blank': True, 'allow_null': True},
            'metadata': {'required': False},
        }

    def validate(self, attrs):
        edge = self.instance
        source = attrs.get('source', edge.source if edge else None)
        target = attrs.get('target', edge.target if edge else None)
        if source and target:
            if source.id == target.id:
                raise serializers.ValidationError('Edge source and target must be different nodes.')
            if edge and (source.canvas_id != edge.canvas_id or target.canvas_id != edge.canvas_id):
                raise serializers.ValidationError('Edge source and target must belong to the same canvas as the edge.')
        return attrs


class CanvasGraphSerializer(serializers.ModelSerializer):
    nodes = NodeSerializer(many=True, read_only=True)
    edges = EdgeSerializer(many=True, read_only=True)

    class Meta:
        model = Canvas
        fields = ['id', 'title', 'viewport', 'nodes', 'edges']


class BatchDeleteNodeSerializer(serializers.Serializer):
    def delete_nodes(self, canvas_id):
        from .models import Edge, Node
        nodes_to_delete = Node.objects.filter(canvas_id=canvas_id, status='REVIEW')
        node_ids = list(nodes_to_delete.values_list('id', flat=True))

        edges_to_delete = Edge.objects.filter(source__in=node_ids) | Edge.objects.filter(target__in=node_ids)
        edge_ids = list(edges_to_delete.values_list('id', flat=True))

        edges_to_delete.delete()
        nodes_to_delete.delete()

        return node_ids, edge_ids


class CanvasGraphImportSerializer(serializers.Serializer):
    canvas_id = serializers.UUIDField()
    nodes = NodeCreateSerializer(many=True)
    edges = ImportEdgeCreateSerializer(many=True, required=False, default=list)

    def _get_canvas(self, canvas_id):
        try:
            return Canvas.objects.get(id=canvas_id)
        except Canvas.DoesNotExist:
            raise serializers.ValidationError(f"Canvas {canvas_id} not found.")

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
        for node in Node.objects.filter(canvas=canvas):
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
                    raise serializers.ValidationError(f"Edge source reference '{source_ref}' is not a valid UUID or created node reference.")
            if target_ref not in created_nodes_map:
                try:
                    missing_node_ids.add(uuid.UUID(target_ref))
                except (ValueError, TypeError):
                    raise serializers.ValidationError(f"Edge target reference '{target_ref}' is not a valid UUID or created node reference.")

        existing_nodes_map = {}
        if missing_node_ids:
            nodes_qs = Node.objects.filter(canvas=canvas, id__in=missing_node_ids)
            for node in nodes_qs:
                existing_nodes_map[str(node.id)] = node

            for node_id in missing_node_ids:
                if str(node_id) not in existing_nodes_map:
                    raise serializers.ValidationError(f"Edge node reference '{node_id}' not found in created nodes or existing canvas nodes.")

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
                raise serializers.ValidationError("Edge source or target node could not be resolved.")

            if source_node.canvas != canvas or target_node.canvas != canvas:
                raise serializers.ValidationError("Edge source or target does not belong to the target canvas.")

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
                    raise serializers.ValidationError(f"Edge source_handle '{source_handle_id}' is not a valid UUID.")
                handle_obj = next((h for h in source_handles if h.id == handle_uuid), None)
                if not handle_obj:
                    raise serializers.ValidationError(f"Edge source_handle '{source_handle_id}' does not belong to source node '{source_node.id}'.")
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
                    raise serializers.ValidationError(f"Edge target_handle '{target_handle_id}' is not a valid UUID.")
                handle_obj = next((h for h in target_handles if h.id == handle_uuid), None)
                if not handle_obj:
                    raise serializers.ValidationError(f"Edge target_handle '{target_handle_id}' does not belong to target node '{target_node.id}'.")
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

    def create(self, validated_data):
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
