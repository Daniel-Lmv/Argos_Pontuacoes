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

## Streamlit — visualização administrativa

O `streamlit_app.py` mostra o ranking geral, o pódio por turno, a tabela recolhível com as notas totais e a metodologia. Nesta etapa ele é somente para visualização; não altera notas.

Na pasta `Pontuacoes`, inicie localmente com:

~~~bash
streamlit run streamlit_app.py
~~~

As credenciais locais ficam em `.streamlit/secrets.toml`, ignorado pelo Git. Para publicar no Streamlit Community Cloud, selecione `Pontuacoes/streamlit_app.py`, configure em **Advanced settings → Secrets** o mesmo conteúdo TOML e mantenha o aplicativo privado. Convide somente os e-mails da empresa que devem visualizar o painel. O login `admin` do app é uma segunda barreira compartilhada; não substitui o controle de acesso da plataforma.

O CSV e o banco SQLite incluem dados individuais e estão rastreados pelo Git. Publique somente a partir do repositório privado e não torne o app público. O Community Cloud permite apenas um app privado por workspace.

## Arquivos internos

O CSV, o banco de notas e a planilha contêm dados individuais e já estão rastreados pelo Git. Não envie alterações desses arquivos para repositórios compartilhados. Para operação, mantenha cópias restritas fora da pasta do projeto e use os mesmos argumentos `--csv` e `--banco` em todos os servidores. O Excel gerado contém apenas as notas automáticas.

Em Assiduidade, registre apenas faltas injustificadas confirmadas, inclusive zero. O total da campanha de julho a dezembro de 2026 é compartilhado entre a coleta até novembro e a coleta com dezembro. Para regenerar o Excel, use gerar_pontuacoes.py com o mesmo --banco.
