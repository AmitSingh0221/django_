from rest_framework import generics, permissions, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from .models import KnowledgeDocument
from .serializers import KnowledgeDocumentSerializer
from .services import index_document

ALLOWED_EXTENSIONS = {"pdf", "docx", "txt"}


class DocumentListCreateView(generics.ListCreateAPIView):
    serializer_class = KnowledgeDocumentSerializer
    parser_classes = [MultiPartParser, FormParser]
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return KnowledgeDocument.objects.filter(owner=self.request.user).order_by("-created_at")

    def create(self, request, *args, **kwargs):
        uploaded = request.FILES.get("file")
        if not uploaded:
            return Response(
                {"error": "Upload a file using the 'file' field."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if "." not in uploaded.name:
            return Response(
                {"error": "File must have an extension (.pdf, .docx, or .txt)."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ext = uploaded.name.rsplit(".", 1)[-1].lower()
        if ext not in ALLOWED_EXTENSIONS:
            return Response(
                {"error": "Only PDF, DOCX and TXT are supported."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        obj = KnowledgeDocument.objects.create(
            owner=request.user,
            file=uploaded,
            original_name=uploaded.name,
            status="processing",
        )
        try:
            count = index_document(
                obj.file.path,
                obj.original_name,
                owner_id=request.user.id,
                document_id=obj.id,
            )
            obj.status = "indexed"
            obj.error_message = ""
            obj.save(update_fields=["status", "error_message"])
            return Response(
                {
                    "document": KnowledgeDocumentSerializer(obj, context={"request": request}).data,
                    "chunks_indexed": count,
                },
                status=status.HTTP_201_CREATED,
            )
        except Exception as exc:
            obj.status = "failed"
            obj.error_message = str(exc)
            obj.save(update_fields=["status", "error_message"])
            return Response(
                {
                    "document": KnowledgeDocumentSerializer(obj, context={"request": request}).data,
                    "error": str(exc),
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )