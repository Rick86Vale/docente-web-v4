import csv
import io
from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from academico.models import Aluno, NotaAluno

def eh_professor(user):
    return user.is_authenticated and (user.is_staff or getattr(user, 'tipo_usuario', None) == 'PROFESSOR')

@login_required
@user_passes_test(eh_professor)
def importar_notas_csv(request):
    if request.method == 'POST':
        csv_file = request.FILES.get('arquivo_csv')

        if not csv_file or not csv_file.name.endswith('.csv'):
            messages.error(request, "Por favor, envie um arquivo CSV válido.")
            return redirect('importar_notas_csv')

        try:
            # Lê o arquivo decodificando para utf-8
            decoded_file = csv_file.read().decode('utf-8')
            io_string = io.StringIO(decoded_file)
            
            # Detecta automaticamente o delimitador (vírgula ou ponto e vírgula)
            sample = io_string.read(2048)
            io_string.seek(0)
            dialect = csv.Sniffer().sniff(sample)
            
            reader = csv.reader(io_string, dialect)
            
            importados_count = 0
            erros_linhas = 0

            for row in reader:
                if not row or len(row) < 3:
                    continue  # Linha vazia ou incompleta (precisa de matrícula + pelo menos 1 par de título/nota)
                
                matricula = row[0].strip()
                
                # Busca o aluno pelo username (matrícula)
                try:
                    aluno = Aluno.objects.get(user__username=matricula)
                except Aluno.DoesNotExist:
                    erros_linhas += 1
                    continue

                # Processa os pares de Colunas: [Título, Nota, Título, Nota, ...]
                pares = row[1:]
                for i in range(0, len(pares) - 1, 2):
                    titulo = pares[i].strip()
                    nota_str = pares[i+1].strip().replace(',', '.') # Suporta vírgula decimal

                    if not titulo or not nota_str:
                        continue

                    try:
                        valor_nota = float(nota_str)
                        
                        # Salva ou atualiza a nota para evitar duplicatas duplicadas idênticas
                        NotaAluno.objects.update_or_create(
                            aluno=aluno,
                            titulo=titulo,
                            professor=request.user,
                            defaults={'nota': valor_nota}
                        )
                        importados_count += 1
                    except ValueError:
                        erros_linhas += 1

            messages.success(request, f"Importação concluída! {importados_count} notas registradas com sucesso.")
            if erros_linhas > 0:
                messages.warning(request, f"Algumas linhas/valores foram ignorados devido a matrículas não encontradas ou valores inválidos.")
            
            return redirect('importar_notas_csv')

        except Exception as e:
            messages.error(request, f"Erro ao processar o arquivo: {e}")
            return redirect('importar_notas_csv')

    return render(request, 'academico/notas/importar_notas.html')