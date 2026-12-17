from rest_framework import serializers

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
    """Field validation only; persistence is CanvasGraphImportService."""

    canvas_id = serializers.UUIDField()
    nodes = NodeCreateSerializer(many=True)
    edges = ImportEdgeCreateSerializer(many=True, required=False, default=list)
