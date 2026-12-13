# Path: questoes/urls_publico.py
# Questionário por link (sem login nem cadastro): /q/<token>/...  Ver questoes/publico.py.
from django.urls import path
from . import publico

urlpatterns = [
    path('<str:token>/', publico.entrar, name='questionario_link'),
    path('<str:token>/responder/', publico.responder, name='questionario_link_responder'),
    path('<str:token>/infracao/', publico.infracao, name='questionario_link_infracao'),
    path('<str:token>/resultado/', publico.resultado, name='questionario_link_resultado'),
    path('<str:token>/revisao/', publico.revisar, name='questionario_link_revisao'),
]
