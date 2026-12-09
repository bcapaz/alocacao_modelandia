# 🌍 Alocador Modelândia

App em Streamlit que distribui os inscritos da Modelândia nas delegações de cada comitê. A ordem é a de inscrição: quem se inscreveu primeiro escolhe primeiro. Cada pessoa é colocada na primeira das suas opções que ainda estiver livre.

---

## 1. Como rodar

Precisa ter Python 3.10 ou mais recente.

```bash
pip install -r requirements.txt
streamlit run Aloc.py
```

O app abre no navegador, em `http://localhost:8501`.

> Também dá para publicar de graça no [Streamlit Community Cloud](https://streamlit.io/cloud). É só apontar para este repositório e para o arquivo `Aloc.py`.

---

## 2. Como as planilhas têm que chegar

O app recebe **duas planilhas `.xlsx`**: a de **vagas** e a de **inscrições**. A de inscrições pode vir dividida em vários arquivos. Opcionalmente, também recebe o **CSV de uma alocação anterior**.

### 2.1 Planilha de vagas (`.xlsx`)

- **Uma coluna por comitê.** A primeira linha tem o nome do comitê.
- Embaixo do nome, **uma delegação por célula**.
- Cada célula vale **uma vaga**. Se a mesma delegação tiver duas vagas, escreva o nome dela duas vezes.
- Comitês com quantidades diferentes de delegações não são problema. As células vazias são ignoradas.
- Comitê em dupla: a delegação aparece **uma vez só**, porque uma inscrição de dupla ocupa uma vaga para as duas pessoas.

Exemplo:

| CSNU          | OMS       | Gabinete de Guerra |
|---------------|-----------|--------------------|
| Brasil        | Alemanha  | Júlio César        |
| Estados Unidos| Somália   | Pompeu             |
| Irã           | Omã       | Cícero             |
| Iraque        | Mali      |                    |

> **Importante:** escreva os nomes das delegações **exatamente como aparecem no Forms**. O ideal é usar no Forms uma pergunta de lista suspensa com essas mesmas opções. Diferença de acento e de maiúscula/minúscula não atrapalha. Erros de digitação pequenos ("Alemana") o app aceita, mas eles aparecem na conferência (passo 3.4) para vocês checarem.

### 2.2 Planilha de inscrições (respostas do Google Forms, `.xlsx`)

Para exportar: abra as respostas no Google Sheets e vá em **Arquivo → Fazer download → Microsoft Excel (.xlsx)**.

A primeira linha tem que ser o **cabeçalho**, com os títulos das perguntas. A única exceção é uma legenda de **exatamente 3 linhas** em cima: se o app não achar o cabeçalho na linha 1, ele tenta de novo na linha 4. Com legendas de outro tamanho, apague as linhas extras antes de subir o arquivo.

**Colunas obrigatórias.** O app reconhece cada coluna pelo título. Acento e maiúscula/minúscula não importam.

| O que é | O título precisa ter… | Exemplo |
|---|---|---|
| Data/hora da inscrição | `Carimbo`, `Timestamp`, `Data/hora` ou `Data e hora` | `Carimbo de data/hora` *(o Forms cria sozinho)* |
| Nome da pessoa | `Nome completo` (e **não** pode ter "dupla") | `Nome completo:` |
| Comitê de cada opção | **começar com o número** da opção + `opção de comitê` | `1ª opção de comitê:` |
| Delegação de cada opção | **começar com o número** da opção + `opção de delegação` | `1ª opção de delegação:` |

- O número de opções é livre (3, 5…). O app usa toda opção que tiver **as duas** colunas: comitê e delegação.
- ⚠️ Um título como `Opção 1 - comitê` **não** é reconhecido. O número precisa vir **no começo** (`1ª opção de comitê`).
- ⚠️ Se existir outra pergunta com "Nome completo" no título (por exemplo, "Nome completo do responsável"), ela precisa ficar **depois** da coluna do nome do delegado. O app usa a primeira que encontra.

**Colunas opcionais**, recomendadas:

| O que é | O título precisa ter… | Para que serve |
|---|---|---|
| E-mail | `mail` | Detectar inscrição repetida e entrar na planilha final |
| Celular | `celular` ou `telefone` | Entrar na planilha final |
| Instituição | `instituição`, `escola` ou `unidade` | Entrar na planilha final |
| Dupla | `nome` **e** `dupla` | Nome do parceiro em comitê de dupla (ex.: `Nome completo da dupla (se houver):`) |

**Vários arquivos.** Se houver mais de um Forms (por exemplo, lotes diferentes), envie todos de uma vez. O app junta tudo e ordena pela data/hora.

**Datas.** A data pode estar como data do Excel ou como texto no formato brasileiro (`15/03/2026 10:32:00`). As duas formas funcionam. Linhas sem data legível vão para o fim da fila, e o app avisa.

### 2.3 CSV de alocação anterior (opcional)

É o próprio `alocacao_final.csv` baixado do app. Precisa das colunas `Nome`, `Comitê` e `Delegação`. Veja a seção 4.

---

## 3. Passo a passo no app

1. **Arquivos base:** suba a planilha de **vagas** e a(s) de **inscrições**.
2. **Repetidas:** o app mostra quais inscrições vão ser ignoradas por serem repetidas e o motivo de cada uma (veja as regras na seção 5).
3. **Mapeamento de comitês:** para cada comitê escrito no Forms, escolha a coluna correspondente da planilha de vagas. O app já sugere uma, mas **confira**. Escolher "Ignorar" faz o app pular as opções daquele comitê.
4. **Conferência de nomes:** se algum nome de delegação do Forms não bater exatamente com a planilha de vagas, aparece uma tabela com a coluna "Entendido como". O valor ❌ quer dizer que a delegação não foi encontrada naquele comitê.
5. **Delegados Estrela (VIPs):** opcional. Quem for escolhido aqui fura a fila e é alocado primeiro, na opção que vocês indicarem (1ª, 2ª…). Se essa opção não estiver disponível, o app avisa e a pessoa volta para a fila normal.
6. Clique em **🚀 Iniciar Alocação**. A alocação inteira roda de uma vez.

### Tela de resultado

- **Números:** alocados, sem vaga, inscrições repetidas removidas e vagas que sobraram.
- **⚠️ Aviso amarelo:** aparece se alguém ficou sem delegação.
- **Abas:**
  - **Alocados:** quem conseguiu vaga e em qual opção.
  - **Sem vaga:** quem não conseguiu nenhuma opção. A coluna *Observação* explica cada opção, por exemplo: `1ª: Iraque (CSNU) já ocupada; 2ª: 'Narnia' não existe em CSNU`. Nesta aba dá para **alocar manualmente** em uma das vagas que sobraram.
  - **Repetidas:** inscrições que foram descartadas, com o motivo.
  - **Vagas restantes:** o que sobrou em cada comitê.
- **📥 Baixar Planilha Final (CSV):** baixa todo mundo, alocado ou não, com estas colunas: `Timestamp, Nome, Comitê, Delegação, Opção, Dupla, Observação, E-mail, Celular, Instituição`. O arquivo é separado por vírgula. No Google Sheets ele abre direto. No Excel em português, use **Dados → De Texto/CSV**, porque se você abrir com duplo clique ele pode cair todo numa coluna só.
- **🔄 Novo Processo:** apaga tudo e volta para o início.

> Baixe o CSV **antes** de fechar ou recarregar a página. O app não salva nada sozinho.

---

## 4. Continuar de onde parou

Serve para quando novas inscrições chegarem depois de uma alocação já divulgada.

1. Guarde o `alocacao_final.csv` da rodada anterior. Se vocês tiraram alguém (por exemplo, por falta de pagamento), apague a linha dessa pessoa no CSV.
2. Rode o app de novo com a planilha de vagas e as inscrições **completas**, as antigas e as novas.
3. Em **"Continuar de onde parou?"**, suba o CSV anterior.

Resultado:
- Quem já estava alocado **continua na mesma delegação**.
- Quem estava `NÃO ALOCADO` é processado de novo.
- As inscrições novas entram na fila pela ordem de data.

---

## 5. Regras de alocação

- **Ordem:** pela data/hora da inscrição. Quem se inscreveu primeiro escolhe primeiro. Os VIPs vêm antes de todos.
- **Opções:** a pessoa é colocada na **primeira opção que estiver livre**. Se uma delegação já foi ocupada, o app passa para a próxima opção. Ele **nunca** troca por um país de nome parecido.
- **Sem vaga:** se nenhuma opção estiver disponível, a pessoa fica `NÃO ALOCADO` com o motivo e aparece no aviso da tela final.
- **Duplas:** a inscrição é feita por uma pessoa só, que coloca o nome da dupla. Essa inscrição ocupa **uma** delegação para as duas pessoas.
- **Inscrições repetidas:** vale sempre a **primeira** inscrição. Conta como repetida quando:
  - o e-mail é igual ao de uma inscrição anterior;
  - o nome é igual ao de uma inscrição anterior;
  - a pessoa já tinha sido indicada como **dupla** em uma inscrição anterior.
  
  Tem um caso que só gera aviso, sem remover ninguém: a pessoa indica como dupla alguém que **já tinha uma inscrição própria antes**. Isso aparece na *Observação* para vocês conferirem.
- **Pagamento:** o app **não** olha pagamento. A alocação é feita por ordem de inscrição, e quem não pagou é retirado manualmente depois.

---

## 6. Problemas comuns

| Mensagem / sintoma | O que fazer |
|---|---|
| "Não encontrei a coluna de Data/Hora" | O cabeçalho não está na linha 1 (nem na linha 4), ou a coluna foi renomeada. Ela precisa ter "Carimbo", "Timestamp", "Data/hora" ou "Data e hora" no título. |
| "Não encontrei a coluna 'Nome completo'" | Renomeie a pergunta para ter "Nome completo" no título. |
| "Não encontrei as colunas '1ª opção de comitê:'…" | Os títulos das opções precisam começar com o número: `1ª opção de comitê:` / `1ª opção de delegação:`. |
| Muita gente sem vaga com "comitê … não foi mapeado" | Faltou mapear esse comitê no passo 3, ou ele ficou como "Ignorar". |
| Muita gente sem vaga com "'X' não existe em …" | O nome no Forms está diferente do nome na planilha de vagas. Corrija a planilha de vagas ou o mapeamento de comitê. |
| Pessoa repetida não foi detectada | O nome foi escrito diferente (ex.: "João Silva" e "João da Silva") **e** o e-mail também é diferente. Remova a linha à mão. |
