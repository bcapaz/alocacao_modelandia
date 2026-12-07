import io
import re
import difflib
import unicodedata

import numpy as np
import pandas as pd
import streamlit as st

# --- Configuração da Página ---
st.set_page_config(page_title="Alocador Interativo", page_icon="🌍", layout="wide")

# Nomes padronizados das colunas (o código renomeia as colunas do Forms para esses)
COL_TEMPO = 'Carimbo de data/hora'
COL_NOME = 'Nome completo:'
COL_DUPLA = 'Nome completo da dupla (se houver):'
NAO_ALOCADO = 'NÃO ALOCADO'

# Quão parecido um nome precisa ser para ser aceito como erro de digitação (0 a 1).
# Alto de propósito: só pega coisas tipo "Alemana" -> "Alemanha".
CUTOFF_NOME = 0.9


# =====================================================================
# FUNÇÕES AUXILIARES (sem interface)
# =====================================================================
def normalize_text(text):
    if text is None or (np.isscalar(text) and pd.isna(text)):
        return ""
    text = unicodedata.normalize('NFKD', str(text).upper()).encode('ASCII', 'ignore').decode('ascii')
    return " ".join(text.split())  # tira espaços duplos/nas pontas


def resolver_delegacao(pedido, delegacoes_do_comite):
    """Descobre qual delegação OFICIAL do comitê a pessoa pediu.

    Compara com a lista COMPLETA do comitê (não só com as vagas livres). Assim,
    se a pessoa pediu Iraque e o Iraque já foi ocupado, a função devolve
    "Iraque" mesmo assim, e quem chamou percebe que está ocupado. Antes, o código
    comparava só com as vagas livres e acabava devolvendo "Irã".

    Retorna (nome_oficial ou None, foi_aproximado: bool).
    """
    req = normalize_text(pedido)
    if not req:
        return None, False

    oficiais = {}
    for d in delegacoes_do_comite:
        oficiais.setdefault(normalize_text(d), d)

    # 1) igual (ignorando acento/maiúscula)
    if req in oficiais:
        return oficiais[req], False
    # 2) igual à parte antes de " - " (ex.: "Brasil - BRA")
    antes_hifen = req.split(' - ')[0].strip()
    if antes_hifen in oficiais:
        return oficiais[antes_hifen], False
    # 3) erro de digitação (bem parecido)
    m = difflib.get_close_matches(req, list(oficiais), n=1, cutoff=CUTOFF_NOME)
    if m:
        return oficiais[m[0]], True
    return None, False


def achar_coluna(colunas, contem_algum, contem_todos=(), excluir=()):
    """Acha uma coluna pelo nome, ignorando acento/maiúscula."""
    for c in colunas:
        n = normalize_text(c)
        if any(t in n for t in contem_algum) and all(t in n for t in contem_todos) \
                and not any(e in n for e in excluir):
            return c
    return None


def achar_colunas_opcoes(colunas):
    """Acha os pares (nº, coluna de comitê, coluna de delegação), quantas opções existirem."""
    comites, delegacoes = {}, {}
    for c in colunas:
        m = re.match(r'^(\d+)\D{0,3}OPCAO DE (COMITE|DELEGACAO)', normalize_text(c))
        if m:
            (comites if m.group(2) == 'COMITE' else delegacoes)[int(m.group(1))] = c
    return [(i, comites[i], delegacoes[i]) for i in sorted(comites) if i in delegacoes]


def converter_datas(serie):
    """Converte a coluna de data para data de verdade (aceita 15/03/2026 10:00 etc.)."""
    if pd.api.types.is_datetime64_any_dtype(serie):
        return serie
    return pd.to_datetime(serie, dayfirst=True, errors='coerce', format='mixed')


@st.cache_data(show_spinner=False)
def ler_excel(conteudo: bytes, skiprows: int = 0):
    return pd.read_excel(io.BytesIO(conteudo), skiprows=skiprows)


def preparar_inscricoes(arquivos):
    """Lê os arquivos do Forms, padroniza colunas e ordena por data. Retorna (df, erros)."""
    termos_tempo = ('CARIMBO', 'TIMESTAMP', 'DATA/HORA', 'DATA E HORA')
    dfs, erros = [], []
    for nome_arq, conteudo in arquivos:
        df = ler_excel(conteudo).copy()
        df.columns = df.columns.astype(str).str.strip()
        col_tempo = achar_coluna(df.columns, termos_tempo)
        if not col_tempo:  # tenta pulando as 3 linhas de legenda
            df = ler_excel(conteudo, 3).copy()
            df.columns = df.columns.astype(str).str.strip()
            col_tempo = achar_coluna(df.columns, termos_tempo)
        if not col_tempo:
            erros.append(f"Não encontrei a coluna de Data/Hora no arquivo {nome_arq}.")
            continue
        col_nome = achar_coluna(df.columns, ('NOME COMPLETO',), excluir=('DUPLA',))
        if not col_nome:
            erros.append(f"Não encontrei a coluna 'Nome completo' no arquivo {nome_arq}.")
            continue
        col_dupla = achar_coluna(df.columns, ('NOME',), contem_todos=('DUPLA',))
        renomear = {col_tempo: COL_TEMPO, col_nome: COL_NOME}
        if col_dupla:
            renomear[col_dupla] = COL_DUPLA
        df = df.rename(columns=renomear)
        df[COL_TEMPO] = converter_datas(df[COL_TEMPO])
        df['Arquivo'] = nome_arq
        dfs.append(df)

    if not dfs:
        return None, erros
    insc = pd.concat(dfs, ignore_index=True)
    if COL_DUPLA not in insc.columns:
        insc[COL_DUPLA] = np.nan
    # 'stable' mantém a ordem original em empates; quem está sem data vai pro fim
    insc = insc.sort_values(by=COL_TEMPO, kind='stable', na_position='last').reset_index(drop=True)
    return insc, erros


def remover_duplicadas(df):
    """Mantém só a PRIMEIRA inscrição de cada pessoa (pela ordem de data).

    É considerada repetida a inscrição com:
      - e-mail igual ao de uma inscrição anterior;
      - nome igual ao de uma inscrição anterior;
      - nome de alguém que já foi colocado como DUPLA numa inscrição anterior
        (a dupla não precisa se inscrever; se se inscreveu, a segunda vira repetida).
    Retorna (df_mantidas, df_removidas).
    """
    col_email = achar_coluna(df.columns, ('MAIL',))
    emails_vistos, nomes_vistos = {}, {}
    manter, removidas, obs = [], [], {}

    for idx, row in df.iterrows():
        nome = row.get(COL_NOME)
        n_nome = normalize_text(nome)
        email = ""
        if col_email and not pd.isna(row[col_email]):
            email = str(row[col_email]).strip().lower()
        dupla = row.get(COL_DUPLA)
        n_dupla = normalize_text(dupla)

        motivo = None
        if not n_nome:
            motivo = "Linha sem nome"
        elif email and email in emails_vistos:
            motivo = f"E-mail repetido (já inscrito como {emails_vistos[email]})"
        elif n_nome in nomes_vistos:
            motivo = nomes_vistos[n_nome]

        if motivo:
            removidas.append({**row.to_dict(), 'Motivo da remoção': motivo})
            continue

        manter.append(idx)
        if email:
            emails_vistos[email] = nome
        nomes_vistos[n_nome] = f"Nome repetido (já tem inscrição anterior de {nome})"
        if n_dupla:
            if n_dupla in nomes_vistos:
                # a dupla indicada já tinha inscrição própria antes: não removemos, só avisamos
                obs[idx] = f"⚠️ Dupla indicada ({dupla}) já tinha inscrição própria — conferir"
            else:
                nomes_vistos[n_dupla] = f"Já está como dupla na inscrição de {nome}"

    mantidas = df.loc[manter].copy()
    mantidas['Obs. inscrição'] = [obs.get(i, "") for i in manter]
    return mantidas.reset_index(drop=True), pd.DataFrame(removidas)


def extrair_dados_pessoais(row):
    """Busca dinamicamente colunas de contato na linha do forms"""
    if row is None:
        return {'E-mail': '', 'Celular': '', 'Instituição': ''}
    email = next((row[c] for c in row.keys() if 'mail' in str(c).lower() and not pd.isna(row[c])), "")
    celular = next((row[c] for c in row.keys() if ('celular' in str(c).lower() or 'telefone' in str(c).lower()) and not pd.isna(row[c])), "")
    instituicao = next((row[c] for c in row.keys() if ('instituição' in str(c).lower() or 'unidade' in str(c).lower() or 'escola' in str(c).lower()) and not pd.isna(row[c])), "")
    return {'E-mail': email, 'Celular': celular, 'Instituição': instituicao}


def tentar_alocar(row, opcoes, committee_map, todas, livres, nomes_comite):
    """Tenta as opções da pessoa em ordem.

    Retorna (comite, delegacao, nº_opcao, observacao). Se nenhuma deu certo,
    comite/delegacao vêm None e a observação explica o motivo de cada opção.
    """
    motivos = []
    for i, c_col, d_col in opcoes:
        comite_form, pedido = row.get(c_col), row.get(d_col)
        if pd.isna(comite_form) or pd.isna(pedido) or not str(pedido).strip():
            continue
        c_code = committee_map.get(normalize_text(comite_form))
        if not c_code:
            motivos.append(f"{i}ª: comitê '{comite_form}' não foi mapeado")
            continue
        nome_c = nomes_comite[c_code]
        oficial, aproximado = resolver_delegacao(pedido, todas[c_code])
        if not oficial:
            motivos.append(f"{i}ª: '{pedido}' não existe em {nome_c}")
            continue
        if oficial not in livres[c_code]:
            motivos.append(f"{i}ª: {oficial} ({nome_c}) já ocupada")
            continue
        obs = f"'{pedido}' entendido como '{oficial}'" if aproximado else ""
        return c_code, oficial, i, obs
    return None, None, None, "; ".join(motivos) or "Nenhuma opção preenchida"


def montar_registro(row, comite, delegacao, opcao, obs):
    dados = {
        'Timestamp': row.get(COL_TEMPO), 'Nome': row.get(COL_NOME),
        'Comitê': comite, 'Delegação': delegacao, 'Opção': opcao,
        'Dupla': row.get(COL_DUPLA, ""), 'Observação': obs,
    }
    dados.update(extrair_dados_pessoais(row))
    obs_insc = row.get('Obs. inscrição', "")
    if isinstance(obs_insc, str) and obs_insc:
        dados['Observação'] = (dados['Observação'] + " | " if dados['Observação'] else "") + obs_insc
    return dados


def sugerir_mapeamento(comite_form, colunas_vagas):
    """Sugere qual coluna da planilha de vagas corresponde ao comitê do Forms (só sugestão)."""
    n = normalize_text(comite_form)
    norm = {normalize_text(c): c for c in colunas_vagas}
    if n in norm:
        return norm[n]
    for nc, c in norm.items():
        if nc and (nc in n.split() or n.startswith(nc + " ") or nc.startswith(n + " ")):
            return c
    m = difflib.get_close_matches(n, list(norm), n=1, cutoff=0.75)
    return norm[m[0]] if m else None


def tabela_vagas(livres, nomes_comite):
    max_len = max([len(v) for v in livres.values()], default=0)
    return pd.DataFrame({nomes_comite[k]: v + [""] * (max_len - len(v)) for k, v in livres.items()})


# === INTERFACE ===
# --- Variáveis de Memória (Estado da Sessão) ---
if 'status' not in st.session_state:
    st.session_state.status = 'setup'  # setup, finished
    st.session_state.allocated = []
    st.session_state.removidas = pd.DataFrame()
    st.session_state.avisos = []
    st.session_state.todas = {}         # comitê -> lista COMPLETA de delegações
    st.session_state.livres = {}        # comitê -> delegações ainda livres
    st.session_state.nomes_comite = {}  # comitê normalizado -> nome original da coluna


# =====================================================================
# FASE 1: SETUP (Upload e Mapeamento)
# =====================================================================
if st.session_state.status == 'setup':
    st.title("🌍 Alocador Interativo - Setup")

    st.header("📂 1. Arquivos Base")
    col1, col2 = st.columns(2)
    with col1:
        del_file = st.file_uploader("Upload das Vagas (Excel)", type=['xlsx'])
    with col2:
        insc_files = st.file_uploader("Upload das Inscrições (Forms)", type=['xlsx'], accept_multiple_files=True)

    st.header("🔄 2. Continuar de Onde Parou? (Opcional)")
    st.info("Se você já rodou o sistema antes e baixou uma planilha de alocação, faça o upload do CSV dela aqui. "
            "Quem já está alocado nela é mantido; quem estava 'NÃO ALOCADO' é processado de novo.")
    prev_alloc_file = st.file_uploader("Upload da Planilha de Alocação Anterior (CSV)", type=['csv'])

    if del_file and insc_files:
        # Lê Delegações
        delegacoes_df = ler_excel(del_file.getvalue())
        todas_temp, nomes_comite = {}, {}
        for col in delegacoes_df.columns:
            dels = delegacoes_df[col].dropna().astype(str).str.strip().tolist()
            todas_temp[normalize_text(col)] = [d for d in dels if d]
            nomes_comite[normalize_text(col)] = str(col).strip()

        # Lê Inscrições
        insc_df, erros = preparar_inscricoes([(f.name, f.getvalue()) for f in insc_files])
        for e in erros:
            st.error(e)
        if insc_df is None or erros:
            st.stop()

        opcoes = achar_colunas_opcoes(insc_df.columns)
        if not opcoes:
            st.error("Não encontrei as colunas '1ª opção de comitê:' / '1ª opção de delegação:' nas inscrições.")
            st.stop()

        sem_data = insc_df[COL_TEMPO].isna().sum()
        if sem_data:
            st.warning(f"{sem_data} inscrição(ões) sem data/hora legível — elas vão para o fim da fila.")

        insc_df, removidas_df = remover_duplicadas(insc_df)
        st.caption(f"{len(insc_df)} inscrições válidas · {len(opcoes)} opções por pessoa")
        if len(removidas_df):
            with st.expander(f"🗑️ {len(removidas_df)} inscrição(ões) repetida(s) serão ignoradas — ver quais"):
                st.dataframe(removidas_df[[COL_TEMPO, COL_NOME, 'Motivo da remoção']], width='stretch')

        st.divider()

        # Mapeamento
        st.header("🔗 3. Mapeamento de Comitês")
        comites_form = set()
        for _, c_col, _ in opcoes:
            comites_form.update(str(c) for c in insc_df[c_col].dropna().unique() if str(c).strip())

        colunas_vagas = delegacoes_df.columns.tolist()
        opcoes_vagas = ["-- Ignorar --"] + colunas_vagas
        map_cols = st.columns(2)
        committee_map = {}
        for i, comite in enumerate(sorted(comites_form)):
            sugestao = sugerir_mapeamento(comite, colunas_vagas)
            idx_padrao = opcoes_vagas.index(sugestao) if sugestao in opcoes_vagas else 0
            with map_cols[i % 2]:
                escolha = st.selectbox(f"Forms: **{comite}**", opcoes_vagas, index=idx_padrao, key=f"map_{comite}")
                if escolha != "-- Ignorar --":
                    committee_map[normalize_text(comite)] = normalize_text(escolha)

        # Conferência dos nomes que não bateram exatamente
        conferencia = {}
        for _, row in insc_df.iterrows():
            for _, c_col, d_col in opcoes:
                c_code = committee_map.get(normalize_text(row.get(c_col)))
                pedido = row.get(d_col)
                if not c_code or pd.isna(pedido) or not str(pedido).strip():
                    continue
                oficial, aprox = resolver_delegacao(pedido, todas_temp[c_code])
                if oficial is None or aprox:
                    chave = (nomes_comite[c_code], str(pedido).strip(), oficial or "❌ não encontrada")
                    conferencia[chave] = conferencia.get(chave, 0) + 1
        if conferencia:
            with st.expander(f"🔎 {len(conferencia)} nome(s) de delegação do Forms não batem exatamente com a planilha de vagas — conferir"):
                st.dataframe(pd.DataFrame([{'Comitê': k[0], 'Escrito no Forms': k[1], 'Entendido como': k[2], 'Qtd.': v}
                                           for k, v in conferencia.items()]), width='stretch')

        st.divider()

        st.header("🌟 4. Delegados Estrela")
        todos_nomes = insc_df[COL_NOME].dropna().unique().tolist()
        estrelas = st.multiselect("Selecione os VIPs (Eles furam a fila):", todos_nomes)
        config_estrelas = {}
        if estrelas:
            cols_star = st.columns(3)
            for i, nome in enumerate(estrelas):
                with cols_star[i % 3]:
                    config_estrelas[nome] = st.selectbox(f"Opção para {nome}:", [o[0] for o in opcoes], key=f"opt_{nome}")

        if st.button("🚀 Iniciar Alocação", type="primary", width='stretch'):
            todas = {k: list(v) for k, v in todas_temp.items()}
            livres = {k: list(v) for k, v in todas_temp.items()}
            allocated, avisos, ja_alocados = [], [], set()

            # --- ALOCAÇÃO ANTERIOR (SE EXISTIR) ---
            if prev_alloc_file:
                try:
                    prev_df = pd.read_csv(prev_alloc_file)
                    if not all(c in prev_df.columns for c in ['Nome', 'Comitê', 'Delegação']):
                        avisos.append("O CSV anterior não tem as colunas Nome/Comitê/Delegação — foi ignorado.")
                    else:
                        for _, row in prev_df.iterrows():
                            comite, delegacao = str(row['Comitê']), str(row['Delegação'])
                            if comite == NAO_ALOCADO or delegacao == NAO_ALOCADO or pd.isna(row['Comitê']):
                                continue
                            c_code = normalize_text(comite)
                            if c_code not in todas:
                                avisos.append(f"CSV anterior: comitê '{comite}' de {row['Nome']} não existe na planilha de vagas.")
                                continue
                            oficial, _ = resolver_delegacao(delegacao, todas[c_code])
                            if oficial is None or oficial not in livres[c_code]:
                                avisos.append(f"CSV anterior: {delegacao} ({comite}) de {row['Nome']} não está livre/não existe — confira.")
                            else:
                                livres[c_code].remove(oficial)
                            reg = row.to_dict()
                            reg['Comitê'] = nomes_comite[c_code]
                            allocated.append(reg)
                            ja_alocados.add(normalize_text(row['Nome']))
                except Exception as e:
                    st.error(f"Erro ao ler arquivo anterior: {e}")
                    st.stop()

            # --- ESTRELAS (VIPs) ---
            for nome in estrelas:
                if normalize_text(nome) in ja_alocados:
                    continue
                p_row = insc_df[insc_df[COL_NOME] == nome].iloc[0]
                op = config_estrelas[nome]
                opcao_vip = [o for o in opcoes if o[0] == op]
                c_code, dele, _, obs = tentar_alocar(p_row, opcao_vip, committee_map, todas, livres, nomes_comite)
                if c_code:
                    allocated.append(montar_registro(p_row, nomes_comite[c_code], dele, f"{op}ª (VIP)", obs))
                    livres[c_code].remove(dele)
                    ja_alocados.add(normalize_text(nome))
                else:
                    avisos.append(f"VIP {nome}: a {op}ª opção não deu certo ({obs}). Entrou na fila normal.")

            # --- TODO MUNDO, POR ORDEM DE INSCRIÇÃO ---
            for _, row in insc_df.iterrows():
                if normalize_text(row[COL_NOME]) in ja_alocados:
                    continue
                c_code, dele, op, obs = tentar_alocar(row, opcoes, committee_map, todas, livres, nomes_comite)
                if c_code:
                    allocated.append(montar_registro(row, nomes_comite[c_code], dele, f"{op}ª", obs))
                    livres[c_code].remove(dele)
                else:
                    allocated.append(montar_registro(row, NAO_ALOCADO, NAO_ALOCADO, "—", obs))
                ja_alocados.add(normalize_text(row[COL_NOME]))

            st.session_state.allocated = allocated
            st.session_state.removidas = removidas_df
            st.session_state.avisos = avisos
            st.session_state.todas = todas
            st.session_state.livres = livres
            st.session_state.nomes_comite = nomes_comite
            st.session_state.status = 'finished'
            st.rerun()


# =====================================================================
# FASE 2: RESULTADO
# =====================================================================
if st.session_state.status == 'finished':
    st.title("🎉 Alocação Concluída!")

    df_final = pd.DataFrame(st.session_state.allocated)
    if df_final.empty:
        df_final = pd.DataFrame(columns=['Timestamp', 'Nome', 'Comitê', 'Delegação', 'Opção', 'Dupla', 'Observação'])
    alocados = df_final[df_final['Comitê'] != NAO_ALOCADO]
    sem_vaga = df_final[df_final['Comitê'] == NAO_ALOCADO]
    removidas = st.session_state.removidas
    livres = st.session_state.livres

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Alocados", len(alocados))
    m2.metric("Sem vaga", len(sem_vaga))
    m3.metric("Inscrições repetidas removidas", len(removidas))
    m4.metric("Vagas que sobraram", sum(len(v) for v in livres.values()))

    if len(sem_vaga):
        st.warning(f"⚠️ {len(sem_vaga)} pessoa(s) ficaram SEM DELEGAÇÃO: nenhuma das opções delas estava disponível. "
                   "Veja o motivo na aba 'Sem vaga' (dá pra alocar manualmente lá).")
    for aviso in st.session_state.avisos:
        st.warning(aviso)

    csv = df_final.to_csv(index=False).encode('utf-8-sig')
    st.download_button("📥 Baixar Planilha Final (CSV)", data=csv, file_name='alocacao_final.csv',
                       mime='text/csv', type="primary")

    tab_aloc, tab_nao, tab_rep, tab_vagas = st.tabs(
        [f"✅ Alocados ({len(alocados)})", f"⚠️ Sem vaga ({len(sem_vaga)})",
         f"🗑️ Repetidas ({len(removidas)})", "📋 Vagas restantes"])

    with tab_aloc:
        st.dataframe(alocados, width='stretch')

    with tab_nao:
        if sem_vaga.empty:
            st.success("Todo mundo conseguiu delegação!")
        else:
            st.dataframe(sem_vaga[['Timestamp', 'Nome', 'Dupla', 'Observação', 'E-mail', 'Celular']]
                         if 'E-mail' in sem_vaga.columns else sem_vaga, width='stretch')

            st.subheader("🛠️ Alocar manualmente")
            comites_com_vaga = [k for k, v in livres.items() if v]
            if not comites_com_vaga:
                st.info("Não sobrou nenhuma vaga em nenhum comitê.")
            else:
                c1, c2, c3 = st.columns(3)
                pessoa_idx = c1.selectbox("Pessoa:", sem_vaga.index.tolist(),
                                          format_func=lambda i: str(df_final.loc[i, 'Nome']))
                comite = c2.selectbox("Comitê:", comites_com_vaga,
                                      format_func=lambda k: st.session_state.nomes_comite[k])
                dele = c3.selectbox("Delegação:", livres[comite])
                if st.button("✅ Confirmar alocação manual", type="primary"):
                    reg = st.session_state.allocated[pessoa_idx]
                    reg['Comitê'] = st.session_state.nomes_comite[comite]
                    reg['Delegação'] = dele
                    reg['Opção'] = "MANUAL"
                    st.session_state.livres[comite].remove(dele)
                    st.rerun()

    with tab_rep:
        if removidas.empty:
            st.success("Nenhuma inscrição repetida.")
        else:
            st.dataframe(removidas, width='stretch')

    with tab_vagas:
        st.dataframe(tabela_vagas(livres, st.session_state.nomes_comite), width='stretch')

    st.divider()
    if st.button("🔄 Novo Processo"):
        st.session_state.clear()
        st.rerun()
