"""Espace élève : accueil, correction des quiz par l'API, badges."""
import json

from django.contrib.sessions.middleware import SessionMiddleware
from django.test import RequestFactory
from django.urls import reverse


class QuizApiMixin:
    def submit(self, quiz, answers):
        return self.client.post(
            reverse("api_submit_quiz", args=[quiz.id]),
            data=json.dumps({"answers": answers}),
            content_type="application/json",
        )


class PreviewRequestMixin:
    def make_request(self, user):
        request = RequestFactory().get("/eleve/")
        request.user = user
        SessionMiddleware(lambda r: None).process_request(request)
        return request

