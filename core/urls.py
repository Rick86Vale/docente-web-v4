# Path: core/urls.py 
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.shortcuts import redirect

urlpatterns = [
    # ==========================================
    # SEÇÃO 1: ADMINISTRAÇÃO E RAIZ
    # ==========================================
    path('admin/', admin.site.urls),
    path('', lambda request: redirect('login'), name='home'),

    # ==========================================
    # SEÇÃO 2: MÓDULOS DO SISTEMA
    # ==========================================
    path('usuarios/', include('usuarios.urls')),
    path('academico/', include('academico.urls')),
    path('indicadores/', include('indicadores.urls')),
    path('questoes/', include('questoes.urls')),
    path('provas/', include('provas.urls')),
]

# ==========================================
# SEÇÃO 3: CONFIGURAÇÃO DE MÍDIA (DEBUG)
# ==========================================
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)