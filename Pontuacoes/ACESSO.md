# Painéis de premiação

Execute na pasta Pontuacoes, em terminais separados, com Python, pandas, openpyxl e tzdata disponíveis. Se usar uv, substitua `python` por `uv run --with pandas --with openpyxl --with tzdata python`.

## Administração

`python painel.py` abre o servidor em http://127.0.0.1:8000. O acesso administrativo é local e sem senha. Use em estação restrita. Em Pontuações, apagar a nota manual também remove sua justificativa. O banco guarda a justificativa atual, sem histórico de versões.

## Área individual

`python painel.py --operadores --porta 8001 --empresa "Argos"` permite testar em http://127.0.0.1:8001. Para uso na rede interna, acrescente `--host IP_DA_MAQUINA --certificado caminho/certificado.pem --chave caminho/chave.pem` com certificado confiável válido para esse IP. Mantenha as chaves fora do repositório.

Substitua o nome pelo cadastro completo. Entregue o código por canal privado. Quem tiver o código poderá entrar na conta. Uma nova emissão invalida o código anterior e a sessão aberta. Cada entrada encerra a sessão anterior. A sessão dura 30 minutos e o código vale até a revogação ou substituição.

~~~powershell
python painel.py --emitir "NOME COMPLETO"
python painel.py --revogar "NOME COMPLETO"
~~~

Os comandos devem usar o mesmo `--banco` do servidor. O arquivo de acessos fica ao lado desse banco. Revogue acessos ao desligar operadores. Revise a minuta em operadores.py antes de liberar a área individual.

## Apresentação

`python painel.py --apresentacao --porta 8002` disponibiliza somente os destaques em http://127.0.0.1:8002. Projete essa janela na reunião. A apresentação não exige senha. Evite expor o servidor na rede.

## Streamlit — administração e área individual

O `streamlit_app.py` oferece acesso administrativo e acesso individual. A administração pode cadastrar as notas de qualidade e ajustar pesos. Cada operador vê o pódio, os três primeiros e sua própria linha nos resultados; não vê a tabela completa dos colegas. A página Critérios e fórmulas fica disponível para todos os operadores e mostra somente a metodologia geral, sem valores individuais. A página Sobre explica a coleta e o uso dos dados.

Na pasta `Pontuacoes`, inicie localmente com:

~~~bash
streamlit run streamlit_app.py
~~~

Configure as credenciais em `.streamlit/secrets.toml` para uso local ou em **Advanced settings → Secrets** do Streamlit Community Cloud. O bloco `[admin]` mantém o login administrativo existente. No bloco `[operadores]`, cadastre cada ID como chave e a senha correspondente como texto entre aspas; as aspas preservam senhas iniciadas com zero. Exemplo de formato:

~~~toml
[admin]
username = "Argos"
password = "SENHA_ADMIN"

[operadores]
"1005" = "SENHA_DO_OPERADOR_1005"
"1007" = "SENHA_DO_OPERADOR_1007"
"1009" = "SENHA_DO_OPERADOR_1009"
"1011" = "SENHA_DO_OPERADOR_1011"
"1012" = "SENHA_DO_OPERADOR_1012"
"1013" = "SENHA_DO_OPERADOR_1013"
"1015" = "SENHA_DO_OPERADOR_1015"
"1025" = "SENHA_DO_OPERADOR_1025"
"1027" = "SENHA_DO_OPERADOR_1027"
"1029" = "SENHA_DO_OPERADOR_1029"
"1031" = "SENHA_DO_OPERADOR_1031"
"1032" = "SENHA_DO_OPERADOR_1032"
"1034" = "SENHA_DO_OPERADOR_1034"
"1035" = "SENHA_DO_OPERADOR_1035"
"1036" = "SENHA_DO_OPERADOR_1036"
"1037" = "SENHA_DO_OPERADOR_1037"
"1038" = "SENHA_DO_OPERADOR_1038"
# Login de demonstração, com dados fictícios e sem acesso ao painel real.
"1000" = "SENHA_DA_DEMONSTRACAO"
~~~

Troque os valores de exemplo pelas senhas fornecidas e não deixe nenhum marcador `SENHA_DO_OPERADOR_...`. As senhas dos operadores não ficam gravadas no código do repositório. Selecione `Pontuacoes/streamlit_app.py` no Streamlit Cloud e mantenha o aplicativo privado, convidando somente as pessoas da empresa autorizadas.

O CSV e o banco SQLite incluem dados individuais e estão rastreados pelo Git. Publique somente a partir do repositório privado e não torne o app público. O Community Cloud permite apenas um app privado por workspace.

## Arquivos internos

O CSV, o banco de notas e a planilha contêm dados individuais e já estão rastreados pelo Git. Não envie alterações desses arquivos para repositórios compartilhados. Para operação, mantenha cópias restritas fora da pasta do projeto e use os mesmos argumentos `--csv` e `--banco` em todos os servidores. O Excel gerado contém apenas as notas automáticas.

Em Assiduidade, registre apenas faltas injustificadas confirmadas, inclusive zero. O total da campanha de julho a dezembro de 2026 é compartilhado entre a coleta até novembro e a coleta com dezembro. Para regenerar o Excel, use gerar_pontuacoes.py com o mesmo --banco.
