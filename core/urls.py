# Path: core/urls.py 
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.shortcuts import redirect

urlpatterns = [
    path('admin/', admin.site.urls),
    
    # Rota raiz redirecionando para o login (ou troque para a view desejada)
    path('', lambda request: redirect('login'), name='home'),
    
    path('usuarios/', include('usuarios.urls')),
    path('academico/', include('academico.urls')),
    path('indicadores/', include('indicadores.urls')),
    
    # Nova inclusão das URLs do app questões
    path('questoes/', include('questoes.urls')),
]

# configuração para inserir imagens no markdown
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)