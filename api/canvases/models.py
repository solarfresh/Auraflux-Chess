from core.constants import EntityStatus
from core.models import BaseModel
from django.db import models

from .constants import EdgeType, HandlePosition, HandleType, NodeType


class Canvas(BaseModel):
    title = models.CharField(max_length=255)
    viewport = models.JSONField(default=dict, blank=True, null=True)


class Node(BaseModel):
    canvas = models.ForeignKey(Canvas, on_delete=models.CASCADE, related_name='nodes', db_index=True)
    label = models.CharField(max_length=255)
    node_type = models.CharField(max_length=20, choices=NodeType.choices, default=NodeType.CONCEPT)
    content = models.TextField(blank=True, null=True)
    source_ref = models.JSONField(default=dict, blank=True, null=True)
    pos_x = models.FloatField()
    pos_y = models.FloatField()
    status = models.CharField(max_length=20, choices=EntityStatus.choices, default=EntityStatus.ACTIVE)
    rationale = models.TextField(blank=True, null=True)


class NodeHandle(BaseModel):
    node = models.ForeignKey(Node, on_delete=models.CASCADE, related_name='handles')
    handle_type = models.CharField(max_length=20, choices=HandleType.choices)
    position = models.CharField(max_length=20, choices=HandlePosition.choices)

    class Meta:
        unique_together = ('node', 'id')


class Edge(BaseModel):
    canvas = models.ForeignKey(Canvas, on_delete=models.CASCADE, related_name='edges', db_index=True)
    source = models.ForeignKey(Node, on_delete=models.CASCADE, related_name='outgoing_edges')
    target = models.ForeignKey(Node, on_delete=models.CASCADE, related_name='incoming_edges')
    label = models.CharField(max_length=255, blank=True, null=True)
    edge_type = models.CharField(max_length=20, choices=EdgeType.choices, default=EdgeType.LINK)
    weight = models.FloatField(default=1.0)
    status = models.CharField(max_length=20, choices=EntityStatus.choices, default=EntityStatus.DRAFT)
    evidence = models.TextField(blank=True, null=True)
    rationale = models.TextField(blank=True, null=True)
    metadata = models.JSONField(default=dict, blank=True)
    source_handle = models.CharField(max_length=255, blank=True, null=True)
    target_handle = models.CharField(max_length=255, blank=True, null=True)
