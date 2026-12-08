"use strict";

const NS = "http://www.w3.org/2000/svg";

function el(tag, attrs, texto) {
  const elemento = document.createElementNS(NS, tag);
  for (const [chave, valor] of Object.entries(attrs || {})) {
    elemento.setAttribute(chave, valor);
  }
  if (texto !== undefined) elemento.textContent = texto;
  return elemento;
}

function graficoBarrasVerticais(dados, rotuloValor) {
  const largura = 960, altura = 300, margem = { topo: 24, direita: 12, base: 44, esquerda: 12 };
  const svg = el("svg", { viewBox: `0 0 ${largura} ${altura}`, role: "presentation" });
  if (!dados.length) {
    svg.appendChild(el("text", { x: 20, y: 40, class: "rotulo-eixo" }, "Sem dados"));
    return svg;
  }
  const maximo = Math.max(...dados.map((d) => d.valor));
  const areaL = largura - margem.esquerda - margem.direita;
  const areaA = altura - margem.topo - margem.base;
  const passo = areaL / dados.length;
  const larguraBarra = Math.min(56, passo * 0.65);
  svg.appendChild(el("line", {
    x1: margem.esquerda, x2: largura - margem.direita,
    y1: margem.topo + areaA, y2: margem.topo + areaA, class: "eixo",
  }));
  dados.forEach((d, i) => {
    const alturaBarra = maximo ? (d.valor / maximo) * areaA : 0;
    const x = margem.esquerda + i * passo + (passo - larguraBarra) / 2;
    const y = margem.topo + areaA - alturaBarra;
    const barra = el("rect", { x, y, width: larguraBarra, height: alturaBarra, class: "barra", rx: 3 });
    const titulo = el("title", {}, `${d.rotulo}: ${rotuloValor(d)}`);
    barra.appendChild(titulo);
    svg.appendChild(barra);
    svg.appendChild(el("text", {
      x: x + larguraBarra / 2, y: y - 6, "text-anchor": "middle", class: "rotulo-valor",
    }, rotuloValor(d)));
    svg.appendChild(el("text", {
      x: x + larguraBarra / 2, y: margem.topo + areaA + 18, "text-anchor": "middle", class: "rotulo-eixo",
    }, d.rotulo));
  });
  return svg;
}

function graficoBarrasHorizontais(dados, rotuloValor) {
  const largura = 960, alturaBarra = 34, espaco = 14, margemEsq = 220;
  const altura = dados.length * (alturaBarra + espaco) + 20;
  const svg = el("svg", { viewBox: `0 0 ${largura} ${altura}`, role: "presentation" });
  if (!dados.length) {
    svg.appendChild(el("text", { x: 20, y: 40, class: "rotulo-eixo" }, "Sem dados"));
    return svg;
  }
  const maximo = Math.max(...dados.map((d) => d.valor));
  const areaL = largura - margemEsq - 140;
  dados.forEach((d, i) => {
    const y = 10 + i * (alturaBarra + espaco);
    const larguraBarra = maximo ? (d.valor / maximo) * areaL : 0;
    svg.appendChild(el("text", {
      x: margemEsq - 10, y: y + alturaBarra / 2 + 4, "text-anchor": "end", class: "rotulo-eixo",
    }, d.rotulo));
    const barra = el("rect", {
      x: margemEsq, y, width: larguraBarra, height: alturaBarra, class: "barra-produto", rx: 3,
    });
    barra.appendChild(el("title", {}, `${d.rotulo}: ${rotuloValor(d)}`));
    svg.appendChild(barra);
    svg.appendChild(el("text", {
      x: margemEsq + larguraBarra + 8, y: y + alturaBarra / 2 + 4, class: "rotulo-valor",
    }, rotuloValor(d)));
  });
  return svg;
}

function preencherTabela(id, linhas) {
  const corpo = document.querySelector(`#${id} tbody`);
  corpo.replaceChildren();
  for (const celulas of linhas) {
    const tr = document.createElement("tr");
    for (const celula of celulas) {
      const td = document.createElement("td");
      td.textContent = celula;
      tr.appendChild(td);
    }
    corpo.appendChild(tr);
  }
}

async function buscar(caminho) {
  const resposta = await fetch(caminho);
  if (!resposta.ok) throw new Error(`Falha em ${caminho}: ${resposta.status}`);
  return resposta.json();
}

function cartao(rotulo, valor, classe) {
  const div = document.createElement("div");
  div.className = "cartao";
  const r = document.createElement("div");
  r.className = "rotulo";
  r.textContent = rotulo;
  const v = document.createElement("div");
  v.className = `valor ${classe || ""}`;
  v.textContent = valor;
  div.append(r, v);
  return div;
}

async function carregar() {
  const [resumo, receita, produtos, inadimplentes, execucoes] = await Promise.all([
    buscar("/api/resumo"),
    buscar("/api/receita-mensal"),
    buscar("/api/top-produtos?limite=5"),
    buscar("/api/inadimplentes"),
    buscar("/api/execucoes?limite=10"),
  ]);

  const cartoes = document.getElementById("cartoes");
  cartoes.replaceChildren(
    cartao("Receita total", resumo.receita_total.formatado, "ok"),
    cartao("Ticket médio", resumo.ticket_medio.formatado),
    cartao("Pedidos concluídos", String(resumo.pedidos_concluidos)),
    cartao("Clientes", String(resumo.clientes)),
    cartao("Total vencido", resumo.total_vencido.formatado,
      resumo.pagamentos_vencidos ? "alerta" : "ok"),
  );

  const graficoReceita = document.getElementById("grafico-receita");
  graficoReceita.replaceChildren(graficoBarrasVerticais(
    receita.map((r) => ({ rotulo: r.ano_mes, valor: r.receita.centavos, formatado: r.receita.formatado })),
    (d) => d.formatado,
  ));
  preencherTabela("tabela-receita", receita.map((r) => [
    r.ano_mes, r.receita.formatado, String(r.pedidos), r.ticket_medio.formatado,
  ]));

  const graficoProdutos = document.getElementById("grafico-produtos");
  graficoProdutos.replaceChildren(graficoBarrasHorizontais(
    produtos.map((p) => ({ rotulo: p.nome, valor: p.receita.centavos, formatado: p.receita.formatado })),
    (d) => d.formatado,
  ));
  preencherTabela("tabela-produtos", produtos.map((p) => [
    p.nome, p.categoria, p.receita.formatado, String(p.itens_vendidos),
  ]));

  preencherTabela("tabela-inadimplentes", inadimplentes.map((c) => [
    c.nome, c.total_vencido.formatado, String(c.pagamentos_vencidos), String(c.dias_atraso_maximo),
  ]));
  document.getElementById("sem-inadimplentes").hidden = inadimplentes.length > 0;

  preencherTabela("tabela-execucoes", execucoes.map((e) => [
    String(e.id), e.inicio.replace("T", " ").slice(0, 19), e.status,
    String(e.linhas_lidas), String(e.linhas_aceitas),
    String(e.linhas_quarentena), String(e.linhas_duplicadas),
  ]));

  try {
    const qualidade = await buscar("/api/qualidade");
    const div = document.getElementById("qualidade");
    const taxa = `${(qualidade.taxa_aceitacao * 100).toFixed(1).replace(".", ",")}%`;
    const motivos = Object.entries(qualidade.motivos_quarentena)
      .map(([motivo, n]) => `${motivo}: ${n}`).join(" · ") || "nenhum";
    div.replaceChildren(
      cartao("Execução", `#${qualidade.id} (${qualidade.status})`),
    );
    const p = document.createElement("p");
    p.textContent = `Aceitação de ${taxa} — ${qualidade.linhas_aceitas} de ${qualidade.linhas_lidas} linhas. `
      + `Quarentena: ${qualidade.linhas_quarentena} (${motivos}). Duplicadas: ${qualidade.linhas_duplicadas}.`;
    div.appendChild(p);
  } catch (erro) {
    document.getElementById("qualidade").textContent = "Nenhuma execução registrada ainda.";
  }
}

document.getElementById("form-upload").addEventListener("submit", async (evento) => {
  evento.preventDefault();
  const status = document.getElementById("upload-status");
  const dados = new FormData(evento.target);
  status.textContent = "Processando arquivo...";
  try {
    const resposta = await fetch("/api/importar", { method: "POST", body: dados });
    const resultado = await resposta.json();
    if (!resposta.ok) throw new Error(resultado.erro || "falha na importação");
    status.textContent = `Importação concluída: ${resultado.aceitas} aceitas, `
      + `${resultado.quarentena} em quarentena.`;
    await carregar();
  } catch (erro) {
    status.textContent = `Erro: ${erro.message}`;
  }
});

carregar().catch((erro) => {
  document.getElementById("cartoes").textContent = `Erro ao carregar indicadores: ${erro.message}`;
});
