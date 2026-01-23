# Pipeline de Segurança — Agente de I.A

Resumo

Este documento descreve um pipeline de segurança e governança de dados para o agente de I.A., focado em evitar vulnerabilidades técnicas e prevenir o vazamento de materiais sensíveis (ex.: materiais de professores) e demais dados pessoais conforme a Lei Geral de Proteção de Dados (LGPD). É um guia técnico e operacional; não substitui orientação jurídica — consulte o DPO / assessoria jurídica para decisões legais.

Objetivos

- Evitar introdução de vulnerabilidades no código, dependências e imagens.
- Detectar e bloquear o envio de materiais sensíveis ou dados pessoais para repositórios ou para uso indevido em treinamento de modelos.
- Garantir conformidade com LGPD por meio de medidas técnicas e administrativas (minimização, anonimização, direito dos titulares, registro de operações).

Escopo

Aplica-se a:
- Repositório de código e seus pipelines de CI/CD;
- Processos de ingestão e preparação de dados para treinamento e inferência;
- Infraestrutura de execução (containers, VMs, servidores de inferência);
- Armazenamento e logs relacionados aos dados e modelos.

Princípios de segurança e privacidade

- Privacidade por design e por padrão.
- Minimização de dados: coletar o mínimo necessário e justificar o propósito.
- Pseudonimização/anônimização de dados pessoais.
- Segurança de ponta a ponta (transporte, armazenamento, processamento).
- Auditoria e rastreabilidade de todas as operações de tratamento.

Requisitos legais (LGPD) — pontos práticos

- Mapear operações de tratamento (Registro de Operações e Propósitos).
- Registrar bases legais para processamento (consentimento, execução de contrato, interesse legítimo, etc.) e manter evidências.
- Implementar processos para exercer direitos dos titulares (acesso, correção, exclusão, portabilidade, revogação de consentimento).
- Notificar incidentes de segurança ao DPO/área jurídica e, quando aplicável, à ANPD e aos titulares, sem demora indevida.
- Manter políticas de retenção e eliminação de dados.

Papéis e responsabilidades

- Controlador: instituição/projeto — define finalidades e responde por conformidade LGPD.
- Operador: equipe técnica que processa dados seguindo orientações do controlador.
- DPO/Assessor Jurídico: ponto de contato para assuntos de proteção de dados.
- Equipe de Segurança/DevOps: responsável pelo pipeline, scans e resposta a incidentes.

Visão geral do pipeline (fases)

1. Controles locais (pré-commit)
2. Validações no PR (pre-merge / CI)
3. Validações pré-deploy (staging)
4. Proteções em runtime e monitoramento (produção)
5. Auditoria contínua e avaliações periódicas (DPIA / revisões)

Controles pré-commit (recomendações)

- Instalar hooks (pre-commit) com checks: formatting, linters, bandit (Python), detect-secrets.
- Bloquear commits que incluam arquivos binários sensíveis (.pdf, .docx) sem classificação e autorização.
- Detectar patterns suspeitos (chaves, tokens, CPFs) localmente antes do push.

Checks obrigatórios no CI (pre-merge)

- CodeQL (SAST) para análise de código fonte.
- Scans de dependências (pip-audit, safety, npm audit, OWASP Dependency-Check).
- Secret scanning (truffleHog, detect-secrets, GitHub secret scanning).
- Container / Image scanning (Trivy, Clair) para imagens Docker.
- Static analysis específico de linguagem (Bandit para Python, etc.).
- Geração e verificação de SBOM (Syft/Anchore).
- DLP / PII detection: script que analisa arquivos adicionados no PR (textos, CSVs, PDFs) e sinaliza presença de dados pessoais ou conteúdo de professores.
- Testes de dados/modelos: verificar amostras de datasets para presença de PII e metadados não autorizados.
- Gates aprovados manualmente para PRs que contenham datasets ou materiais de terceiros (ex.: checkbox de aprovação e revisão por responsável/legal).

Exemplo (esquema) de etapa CI (GitHub Actions / genérico)

- name: Checkout
  uses: actions/checkout@v3

- name: Run secret scan
  run: detect-secrets-hook || trufflehog filesystem .

- name: Dependency scan
  run: pip-audit || npm audit --audit-level=moderate

- name: Run CodeQL
  uses: github/codeql-action/init@v2

- name: DLP/PII scan
  run: scripts/scan_for_pii.py --paths "$GITHUB_WORKSPACE" --fail-on-detection

- name: Block merge on findings
  if: failure
  run: exit 1

Dados e modelo — ingestão e preparação

- Somente ingerir dados com autorização (consentimento documentado ou outra base legal).
- Antes de armazenar, aplicar: validação, classificação, pseudonimização/anonimização.
- Manter um armazenamento "raw" segregado e encriptado com acesso restrito e logs. Usar buckets ou repositórios com IAM restrito.
- Para treinamento preferir: dados sintéticos, dados anonimizados ou amostras que não contenham PII.
- Mapear e versionar datasets (catálogo/metadata) com informação de: origem, finalidade, base legal, data de ingestão, quem aprovou.
- Se for necessário uso de materiais de professores, exigir autorização expressa e registrar autorização no PR e em ROPA.

Detecção automatizada de PII / conteúdo sensível

- Implementar scripts que extraem texto de arquivos (pdfminer / Apache Tika / Tesseract para OCR) e procuram padrões (emails, CPFs, telefones, números de matrícula, nomes de professores quando necessário).
- Exemplo de padrões a detectar (ajustar para reduzir falsos-positivos):
  - CPF: (\b\d{3}\.\d{3}\.\d{3}-\d{2}\b|\b\d{11}\b)
  - Email: \b[\w.-]+@[\w.-]+\.[A-Za-z]{2,}\b
  - Telefone: (\+?55)?\s?\(?.{2,3}\)?\s?\d{4,5}-?\d{4}
- Definir política do que o scanner faz: falha a build, marca como alerta, ou requisita revisão manual conforme o tipo de dado detectado.

Mitigações técnicas para evitar vazamento durante inferência

- Remover ou limitar histórico de conversa que contenha PII antes de armazenar logs.
- Redactar saídas sensíveis: detectar e mascarar PII antes de devolver respostas externas.
- Implementar limites de contexto e taxa para reduzir risco de exfiltração.
- Monitorar respostas atípicas (detecção de "data leakage") e acionar alertas.

Gestão de segredos e chaves

- Guardar segredos em secret managers (HashiCorp Vault, AWS Secrets Manager, Azure Key Vault).
- Não commitar secrets em repositório.
- Rotacionar chaves e permissões periodicamente.

Logging, monitoramento e auditoria

- Logs devem ser minimizados quanto a PII e armazenados de forma encriptada.
- Implementar retenção e políticas de eliminação de logs.
- Integrar com SIEM/alerting para anomalias.
- Auditorias periódicas de datasets, permissões e pipelines.

Resposta a incidentes (esboço)

1. Contenção imediata (isolar infra, revogar credenciais comprometidas).
2. Avaliação de impacto e escopo (que dados foram expostos? quem é afetado?).
3. Notificação interna (DPO, jurídico, executivo) e criação de ticket de incidente.
4. Comunicação à ANPD e titulares conforme aplicável e após orientação jurídica.
5. Post-mortem e ações corretivas (update policies, hardening, treinamento).

Testes e auditorias contínuas

- Scans automáticos diários/semanais para vulnerabilidades conhecidas.
- Testes de penetração e red-team em ambiente isolado.
- Revisões trimestrais de políticas de acesso e inventário de dados.
- Revisões de modelos (model cards) com informações sobre dados usados e riscos de privacidade.

Políticas operacionais e governança

- PR template: exigir classificação de alteração (contém dados pessoais? contém materiais de professores?).
- Gate manual para merges que envolvam datasets/material de terceiros.
- Treinamento obrigatório em LGPD e segurança para toda equipe.
- Lista de contatos em caso de dúvida/incidente (DPO, Segurança, Jurídico).

Checklist de implementação (prioridade inicial)

- [ ] Implementar pre-commit com detect-secrets e linters.
- [ ] Adicionar análise de dependências (pip-audit / npm audit) no CI.
- [ ] Habilitar CodeQL e container scanning no pipeline.
- [ ] Desenvolver script DLP para escanear PRs por PII e conteúdos de professores.
- [ ] Criar política de aprovação manual para ingestão de dados externos.
- [ ] Migrar segredos para um secrets manager e remover do repositório.
- [ ] Documentar fluxo de incidentes e contato do DPO.

Ferramentas úteis

- CodeQL, Bandit, pip-audit, safety, OWASP Dependency-Check
- Trivy, Clair, Syft/Anchore (SBOM)
- detect-secrets, truffleHog, git-secrets
- Tika, pdfminer.six, Tesseract (extração/OCR)
- HashiCorp Vault / AWS Secrets Manager / Azure Key Vault
- GitHub Advanced Security / Snyk / Prisma Cloud / Clair
- Ferramentas DLP (Google Cloud DLP, Azure Purview) ou scripts internos

Notas finais

Este documento é um ponto de partida técnico para construir um pipeline que reduza riscos de segurança e privacidade. A implementação deve ser adaptada ao contexto da instituição e validada com DPO e assessoria jurídica para garantir conformidade plena com LGPD e outras normas aplicáveis.

