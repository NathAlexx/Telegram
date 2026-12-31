# Telegram

Brincadeiras e utilidades do bot de Telegram **@NaxSO_bot** — tudo que é do bot mora neste repositório.

## Estrutura

| Pasta | O que tem |
|---|---|
| [`jogo/`](jogo/) | Flappy Feijão, o jogo gráfico HTML5 que abre dentro do Telegram |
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
- Mensagem sem comando vira conversa direta com o assistente

## O jogo

**Flappy Feijão** 🫘 — toque, clique ou espaço pra voar entre os canos.
Publicado via GitHub Pages em [`jogo/`](jogo/) e ligado ao bot como jogo HTML5 do BotFather.

## Segurança

Nenhum segredo mora aqui: token do bot, estado, lembretes e notas ficam fora do repositório (ver `.gitignore`). A cópia do motor em `bot/` é sanitizada, sem dados pessoais.
