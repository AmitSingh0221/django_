from django.conf import settings
from django.db import models

class KnowledgeDocument(models.Model):
    STATUS_CHOICES = [("uploaded", "Uploaded"), ("indexed", "Indexed"), ("failed", "Failed")]
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    file = models.FileField(upload_to="knowledge_documents/")
    original_name = models.CharField(max_length=255)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="uploaded")
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.original_name
