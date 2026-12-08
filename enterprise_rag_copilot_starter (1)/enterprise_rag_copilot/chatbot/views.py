import inspect
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from .ai_graph import ask_copilot
from .models import ChatMessage
from .serializers import ChatRequestSerializer


class ChatView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = ChatRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        question = serializer.validated_data["question"]
        document_id = request.data.get("document_id")

        try:
            sig = inspect.signature(ask_copilot)
            kwargs = {}
            if "user_id" in sig.parameters:
                kwargs["user_id"] = request.user.id
            if "document_id" in sig.parameters and document_id is not None:
                kwargs["document_id"] = document_id

            result = ask_copilot(question, **kwargs)

            message = ChatMessage.objects.create(
                user=request.user,
                question=question,
                answer=result["answer"],
                sources=result["sources"],
            )

            return Response(
                {
                    "message_id": message.id,
                    "question": question,
                    "answer": result["answer"],
                    "sources": result["sources"],
                    "route": result["route"],
                }
            )
        except Exception as exc:
            return Response(
                {
                    "error": str(exc),
                    "hint": "Check that Ollama is running and required models are pulled.",
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )