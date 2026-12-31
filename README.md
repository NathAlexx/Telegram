# Telegram

Brincadeiras e utilidades do bot de Telegram **@NaxSO_bot** — tudo que é do bot mora neste repositório.

## Estrutura

| Pasta | O que tem |
|---|---|
| [`jogos/`](jogos/) | Galeria de jogos gráficos HTML5: Flappy Feijão, Cobrinha, Memória e Quebra-Bloco |
| [`bot/`](bot/) | Motor do bot: comandos, lembretes que repetem até confirmar, mini-jogos com XP |

## O bot

Bot privado de uso pessoal. Comandos principais:

- `/hoje` — painel do dia: escala, casa, lembretes
- `/lembrete 15 cobrar chamado` — repete a cada 10 min até tocar em **Feito**
- `/diario 18:40 texto` — lembrete todo dia no mesmo horário
- `/chamado 7114788` — cobrar previsão em 2h
- `/plantao`, `/casamento`, `/casa`, `/foco 25`, `/anota`, `/status`
- `/jogo` — batalha de dados, jokenpô e adivinha o número, com XP e badges
- `/grafico` — Flappy Feijão na tela
- `/galeria` — botões pra todos os jogos
- Mensagem sem comando vira conversa direta com o assistente

## Os jogos

**Galeria** 🫘 — Flappy Feijão, Cobrinha, Memória e Quebra-Bloco.
Publicada via GitHub Pages em [`jogos/`](jogos/); o Flappy Feijão também é o jogo HTML5 ligado ao bot no BotFather.

## Segurança

Nenhum segredo mora aqui: token do bot, estado, lembretes e notas ficam fora do repositório (ver `.gitignore`). A cópia do motor em `bot/` é sanitizada, sem dados pessoais.
