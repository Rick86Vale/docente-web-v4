# Path: academico/views/alunos.py

# Módulo responsável pela listagem global de alunos sob a perspectiva do professor ou administrador, filtrando estudantes vinculados às turmas e instituições do usuário autenticado.

import csv
import io
from django.contrib import messages
from django.db import models
from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required, user_passes_test
from academico.models import Aluno, Disciplina, NotaAluno, Turma
from usuarios.views import eh_professor



def eh_professor_ou_admin(user):
    return user.is_authenticated and (user.is_staff or eh_professor(user))

@login_required
@user_passes_test(eh_professor_ou_admin)
def listar_alunos_professor(request):
    user = request.user
    
    if user.is_staff or getattr(user, 'tipo_usuario', None) == 'ADMIN':
        # Admin vê todos os alunos do sistema
        alunos = Aluno.objects.all().distinct().order_by('user__first_name', 'user__username')
    else:
        # Professor vê apenas os alunos matriculados nas turmas cuja instituição ou disciplina ele gerencia,
        # ou se a turma estiver vinculada diretamente a ele (ajuste conforme seu modelo Turma/Instituição).
        # Considerando que a Turma está ligada à Instituição e a Instituição tem um professor:
        turmas_do_professor = Turma.objects.filter(instituicao__professor=user)
        
        # Busca todos os alunos dessas turmas sem duplicar registros
        alunos = Aluno.objects.filter(turmas__in=turmas_do_professor).distinct().order_by('user__first_name', 'user__username')

    return render(request, 'academico/alunos/listar_alunos.html', {'alunos': alunos})


@login_required
@user_passes_test(eh_professor_ou_admin)
def importar_notas_csv(request):
    if request.method == 'POST':
        csv_file = request.FILES.get('arquivo_csv')
        if not csv_file or not csv_file.name.endswith('.csv'):
            messages.error(request, "Por favor, envie um arquivo CSV válido.")
            return redirect('importar_notas_csv')

        try:
            decoded_file = csv_file.read().decode('utf-8')
            io_string = io.StringIO(decoded_file)
            reader = csv.reader(io_string)
            
            importados_count = 0
            for row in reader:
                if not row or len(row) < 4: continue # Precisa de Matricula, Disciplina e pelo menos 1 Título/Nota
                
                matricula = row[0].strip()
                disciplina_termo = row[1].strip()
                
                try:
                    aluno = Aluno.objects.get(user__username=matricula)
                    
                    # Tenta buscar a disciplina pelo ID, Código ou Nome Exato cadastrado pelo professor
                    disciplina = Disciplina.objects.filter(
                        models.Q(pk=disciplina_termo) | 
                        models.Q(codigo__iexact=disciplina_termo) | 
                        models.Q(nome__iexact=disciplina_termo),
                        professor=request.user
                    ).first()

                    pares = row[2:]
                    for i in range(0, len(pares) - 1, 2):
                        titulo = pares[i].strip()
                        nota_val = float(pares[i+1].strip().replace(',', '.'))
                        
                        NotaAluno.objects.update_or_create(
                            aluno=aluno, 
                            disciplina=disciplina, 
                            titulo=titulo, 
                            professor=request.user,
                            defaults={'nota': nota_val}
                        )
                        importados_count += 1
                except (Aluno.DoesNotExist, ValueError):
                    continue
                    
            messages.success(request, f"Importação concluída! {importados_count} notas registradas com sucesso.")
        except Exception as e:
            messages.error(request, f"Erro ao processar o arquivo: {e}")
            
    return render(request, 'academico/notas/importar_notas.html')