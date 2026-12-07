from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from .serializers import ChatRequestSerializer
from .models import ChatMessage
from .ai_graph import ask_copilot

class ChatView(APIView):
    def post(self, request):
        serializer = ChatRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        question = serializer.validated_data["question"]
        try:
            result = ask_copilot(question)
            message = ChatMessage.objects.create(
                user=request.user, question=question,
                answer=result["answer"], sources=result["sources"]
            )
            return Response({
                "message_id": message.id,
                "question": question,
                "answer": result["answer"],
                "sources": result["sources"],
                "route": result["route"],
            })
        except Exception as exc:
            return Response({"error": str(exc),
                             "hint": "Check that Ollama is running and required models are pulled."},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
