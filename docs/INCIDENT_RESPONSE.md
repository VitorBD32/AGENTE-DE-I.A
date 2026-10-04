# Fluxo de Resposta a Incidentes de Segurança e Privacidade

Este documento detalha o plano de resposta a incidentes para o Agente de I.A., focado no atendimento imediato a vazamentos de dados, PII ou acessos indevidos, de acordo com a LGPD.

## 1. Contenção Imediata

Assim que uma anomalia ou vazamento for detectado (seja por logs, alertas do pipeline de CI, ou relato de terceiros):
- Isolar o servidor / contêiner afetado.
- Revogar imediatamente as chaves de API, credenciais de banco e tokens comprometidos (incluindo rotação imediata de chaves no Secrets Manager / GitHub Secrets).
- Bloquear novos acessos (deploy de rule no firewall/WAF, se aplicável).

## 2. Avaliação de Impacto

- Determinar quais dados foram expostos (ex.: materiais de professores, PII de alunos, chaves de API).
- Quantificar o número de titulares afetados.
- Checar logs de acesso segregados (que também não devem conter PII) para traçar a origem do vazamento.

## 3. Notificação Interna e Registro

- A equipe técnica (DevOps/Segurança) deve notificar IMEDIATAMENTE as áreas envolvidas.
- **Contato DPO / Privacidade**: `dpo@instituicao.edu.br` *(substituir pelo contato oficial)*
- **Assessoria Jurídica**: `juridico@instituicao.edu.br` *(substituir pelo contato oficial)*
- Deve ser aberto um Ticket classificado como Incidente de Segurança de Nível Crítico (P1).

## 4. Comunicação Externa (ANPD e Titulares)

Conforme a LGPD, incidentes que possam acarretar risco ou dano relevante aos titulares devem ser comunicados:
- O DPO e o Jurídico serão os responsáveis por avaliar a necessidade e conduzir a notificação formal à **ANPD** e aos **titulares dos dados**, sem demora indevida (idealmente em até 2 dias úteis da ciência do incidente).
- A equipe técnica preparará o relatório de evidências para anexar à comunicação.

## 5. Post-mortem e Correção

Após a crise:
- Realizar reunião de post-mortem para documentar as falhas que levaram ao incidente.
- Implementar novas regras (ex.: ajustes nos scripts DLP `scan_for_pii.py`, `redact_pii()`, ou bloqueios via WAF).
- Promover treinamento (refresher) de LGPD e Secure Coding para a equipe de desenvolvimento.
