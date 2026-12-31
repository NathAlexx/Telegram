# Motor do bot

Código do @NaxSO_bot, em Python puro, sem dependências externas.

| Arquivo | Papel |
|---|---|
| `bot_engine.py` | Motor sempre ligado: comandos, lembretes com repetição e botões, checklist de casa, escala, mini-jogos com XP, jogo HTML5 |
| `telegram_bot.py` | Helper mínimo da API do Telegram |

## Como funciona

- Long polling de `getUpdates`; só o chat privado do dono é atendido, o resto é ignorado
- Lembrete repete a cada 10 min até tocar em **Feito**, **Adiar** ou **Cancelar**
- Mensagem sem comando cai numa caixa de entrada pro assistente responder pelo próprio bot
- Estado (lembretes, notas, XP) fica em JSON local, fora do repositório
- Heartbeat em arquivo pra um vigia reviver o motor se ele cair

## Configuração

Datas e escala ficam no topo do `bot_engine.py` (`SHIFT_ANCHOR`, `SHIFT_EXCEPTIONS`, `WEDDING`). O token nunca entra no código nem no repo.
