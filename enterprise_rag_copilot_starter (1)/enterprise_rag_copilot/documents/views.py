from rest_framework import generics, permissions, status
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.response import Response
from .models import KnowledgeDocument
from .serializers import KnowledgeDocumentSerializer
from .services import index_document

class DocumentListCreateView(generics.ListCreateAPIView):
    serializer_class = KnowledgeDocumentSerializer
    parser_classes = [MultiPartParser, FormParser]

    def get_queryset(self):
        return KnowledgeDocument.objects.filter(owner=self.request.user).order_by("-created_at")

    def create(self, request, *args, **kwargs):
        uploaded = request.FILES.get("file")
        if not uploaded:
            return Response({"error": "Upload a file using the 'file' field."},
                            status=status.HTTP_400_BAD_REQUEST)
        ext = uploaded.name.rsplit(".", 1)[-1].lower()
        if ext not in {"pdf", "docx", "txt"}:
            return Response({"error": "Only PDF, DOCX and TXT are supported."},
                            status=status.HTTP_400_BAD_REQUEST)
        obj = KnowledgeDocument.objects.create(
            owner=request.user, file=uploaded, original_name=uploaded.name
        )
        try:
            count = index_document(obj.file.path, obj.original_name)
            obj.status = "indexed"
            obj.save(update_fields=["status"])
            return Response({"document": KnowledgeDocumentSerializer(obj).data,
                             "chunks_indexed": count}, status=status.HTTP_201_CREATED)
        except Exception as exc:
            obj.status = "failed"
            obj.error_message = str(exc)
            obj.save(update_fields=["status", "error_message"])
            return Response({"document": KnowledgeDocumentSerializer(obj).data,
                             "error": str(exc)},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
