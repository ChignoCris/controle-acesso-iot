// Atualiza o painel com o estado que o servidor manda pelo WebSocket.
const csrf = document.querySelector('meta[name="csrf"]').content;

function definir(id, texto, classe) {
  const el = document.getElementById(id);
  el.textContent = texto;
  if (classe !== undefined) el.className = 'valor ' + classe;
}

function hora(dataHora) {
  return dataHora ? dataHora.slice(11, 19) : '';
}

function dataCurta(dataHora) {
  if (!dataHora) return '';
  const [data, h] = dataHora.split(' ');
  const [a, m, d] = data.split('-');
  return `${d}/${m} ${h.slice(0, 5)}`;
}

function mostrar(e) {
  definir('v-online', e.online ? 'Online' : 'Sem sinal', e.online ? 'bom' : 'ruim');
  definir('v-contato', e.ultimo_contato ? 'último contato ' + dataCurta(e.ultimo_contato) : 'nunca conectou');
  definir('v-porta', e.porta === 'aberta' ? 'Aberta' : e.porta === 'fechada' ? 'Fechada' : '-',
          e.porta === 'aberta' ? 'atencao' : '');
  definir('v-alarme', e.alarme ? 'Ligado' : 'Desligado', e.alarme ? 'ruim' : 'bom');
  definir('v-ultimo-alarme', e.ultimo_alarme ? 'último disparo ' + dataCurta(e.ultimo_alarme) : 'nenhum disparo');
  definir('v-presenca', e.presenca ? 'Movimento' : 'Sem movimento', e.presenca ? 'atencao' : '');
  definir('v-horario', 'horário permitido ' + e.horario + (e.dentro_do_horario ? '' : ' (fora agora)'));

  document.getElementById('faixa-alarme').hidden = !e.alarme;
  document.getElementById('texto-alarme').textContent =
    e.ultimo_alarme ? 'Presença detectada fora do horário às ' + hora(e.ultimo_alarme) + '.' : '';

  document.getElementById('n-autorizados').textContent = e.hoje.autorizados;
  document.getElementById('n-negados').textContent = e.hoje.negados;
  document.getElementById('n-alarmes').textContent = e.hoje.alarmes;

  // monta as linhas com textContent para não interpretar HTML vindo do banco
  const corpo = document.getElementById('eventos');
  corpo.replaceChildren();
  if (!e.eventos.length) {
    const tr = corpo.insertRow();
    const td = tr.insertCell();
    td.colSpan = 4;
    td.className = 'discreto';
    td.textContent = 'Nenhum evento ainda.';
  }
  for (const ev of e.eventos) {
    const tr = corpo.insertRow();
    if (ev.alerta) tr.className = 'linha-alerta';
    for (const valor of [hora(ev.data_hora), ev.descricao, ev.usuario, ev.credencial]) {
      tr.insertCell().textContent = valor;
    }
  }
}

function conectar() {
  const protocolo = location.protocol === 'https:' ? 'wss://' : 'ws://';
  const ws = new WebSocket(protocolo + location.host + '/ws');
  const etiqueta = document.getElementById('conexao');
  ws.onopen = () => { etiqueta.textContent = 'ao vivo'; etiqueta.className = 'etiqueta ao-vivo'; };
  ws.onmessage = (msg) => mostrar(JSON.parse(msg.data));
  ws.onclose = () => {
    etiqueta.textContent = 'reconectando...';
    etiqueta.className = 'etiqueta';
    setTimeout(conectar, 3000);
  };
}

document.querySelectorAll('button[data-acao]').forEach((botao) => {
  botao.addEventListener('click', async () => {
    if (botao.dataset.confirma && !confirm(botao.dataset.confirma)) return;
    const retorno = document.getElementById('retorno-comando');
    botao.disabled = true;
    try {
      const resposta = await fetch('/comando/' + botao.dataset.acao, {
        method: 'POST',
        headers: { 'X-CSRF': csrf },
      });
      const dados = await resposta.json();
      retorno.textContent = dados.mensagem;
    } catch (erro) {
      retorno.textContent = 'Falha ao enviar o comando.';
    } finally {
      botao.disabled = false;
    }
  });
});

mostrar(window.ESTADO_INICIAL);
conectar();
