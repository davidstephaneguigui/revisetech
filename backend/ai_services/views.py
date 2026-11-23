# backend/ai_services/views.py
from rest_framework.response import Response
from rest_framework.views import APIView

from .services import DeepSeekService


class ExplainConceptView(APIView):
    def post(self, request):
        concept = request.data.get("concept")
        if not concept:
            return Response({"error": "Le champ 'concept' est requis."}, status=400)
        service = DeepSeekService()
        explanation = service.generate_explanation(concept)
        return Response({"concept": concept, "explanation": explanation})