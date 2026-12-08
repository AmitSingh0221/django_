from django.contrib import admin
from django.urls import path, include
from django.http import JsonResponse

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/accounts/", include("accounts.urls")),
    path("api/documents/", include("documents.urls")),
    path("api/chat/", include("chatbot.urls")),
    path("", lambda request: JsonResponse({
        "project": "Enterprise IT Support Agentic RAG Copilot",
        "status": "running",
        "api": ["/api/accounts/", "/api/documents/", "/api/chat/"],
    })),
]
