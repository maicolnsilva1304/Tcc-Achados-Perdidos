# Achados & Perdidos da Escola

Projeto de TCC — aplicação web responsiva para a comunidade escolar.

## 1. Como executar no Windows

Requisitos: Python 3.10 ou superior (marque a opção **Add Python to PATH** durante a instalação). Não é necessário instalar MySQL, XAMPP, Node.js ou bibliotecas adicionais. O SQLite já acompanha o Python.

1. Extraia o ZIP para uma pasta, por exemplo `Documentos\Achados_e_Perdidos`.
2. Execute `criar_servidor.bat` e cadastre o primeiro servidor da escola. Escolha seu próprio nome, e-mail e senha. A senha não aparece no terminal enquanto é digitada.
3. Execute `iniciar.bat`. Na primeira execução, o arquivo `.env.example` é copiado para `.env` e o banco é criado automaticamente em `data/achados.sqlite3`.
4. No navegador, abra **http://localhost:8000**. Mantenha a janela do servidor aberta durante o uso.
5. Entre como servidor para registrar um item. Crie uma conta de estudante pela tela de login e teste o fluxo completo de retirada.

Também é possível iniciar pelo terminal dentro da pasta do projeto:

```powershell
Copy-Item .env.example .env
py -3 server.py create-staff
py -3 server.py
```

Se `.env` já existir, não sobrescreva a configuração. No Linux/macOS, use `cp .env.example .env` e `python3 server.py ...`. O comando `python server.py init` cria o banco sem iniciar o servidor. Não abra os arquivos HTML diretamente nem use apenas Live Server: o back-end deve estar em execução.

Não há contas padrão, itens fictícios ou senhas do código original no banco. Os testes criam registros temporários e os removem ao terminar.

## 2. Testar em um celular conectado ao mesmo Wi-Fi

Por padrão, o servidor aceita somente conexões locais. Para apresentação do TCC em uma rede de confiança:

- Descubra o endereço IPv4 do computador com `ipconfig`.
- Edite `.env`: `HOST=0.0.0.0` e `APP_URL=http://SEU_IPV4:8000` (substitua `SEU_IPV4` pelo endereço real, por exemplo `192.168.1.20`). Deixe `COOKIE_SECURE=0` exclusivamente nesse teste HTTP local.
- Reinicie o servidor. Se o firewall solicitar, permita acesso apenas em rede privada. Abra o endereço configurado no celular.

Computador e celular devem estar na mesma rede. Algumas redes escolares isolam dispositivos; nesse caso solicite auxílio da TI. HTTP local não protege dados em trânsito: não use credenciais reais ou dados de estudantes em rede não confiável.

## 3. Recuperação de senha

A recuperação usa um token aleatório de uso único, armazenado somente como hash no banco, com validade de 30 minutos. Ao trocar a senha, todas as sessões da conta são revogadas.

### Demonstração local, sem envio externo

O `.env.example` habilita `DEV_MAILBOX=1`. Ao solicitar recuperação na tela de login, o sistema escreve o e-mail em `data/mailbox/` (arquivo `.eml`). Abra o arquivo em um editor de texto ou cliente de e-mail e acesse o link contido nele. O arquivo é privado e não é disponibilizado por URL do site. Não use o modo de teste com estudantes reais; apague a caixa de teste após a apresentação.

### Envio de e-mails reais

Edite `.env` com os parâmetros fornecidos pelo serviço de e-mail autorizado pela escola:

```ini
DEV_MAILBOX=0
SMTP_HOST=smtp.exemplo.com
SMTP_PORT=587
SMTP_MODE=starttls
SMTP_USER=conta@exemplo.com
SMTP_PASSWORD=senha_de_aplicativo
SMTP_FROM=conta@exemplo.com
APP_URL=https://endereco-real-do-site
COOKIE_SECURE=1
```

Use `SMTP_MODE=ssl` e porta 465 se o provedor exigir TLS implícito. A senha depende do provedor (pode ser senha de aplicativo); não reutilize senhas pessoais nem faça commit de `.env`. Reinicie após alterar a configuração. `APP_URL` precisa ser acessível para quem receber o link. O envio real depende de uma conta SMTP válida e não foi testado com um provedor externo. A resposta de recuperação não revela se o e-mail está cadastrado; erros de SMTP são registrados no terminal.

Opcionalmente, `STUDENT_EMAIL_DOMAINS` aceita uma lista separada por vírgulas de domínios institucionais permitidos. Se vazio, aceita qualquer e-mail válido. Essa restrição não equivale a verificação da propriedade do e-mail; para implantação real, a escola deve aprovar o processo de cadastro e, se necessário, integrar a verificação institucional.

## 4. Funcionalidades e regras de acesso

| Funcionalidade | Estudante | Servidor |
|---|---|---|
| Consultar, buscar e filtrar objetos | Sim | Sim |
| Salvar favoritos | Sim | Não |
| Solicitar retirada com comprovação | Sim | Não |
| Consultar solicitações | Somente próprias | Todas |
| Cadastrar item com foto | Não | Sim |
| Aprovar, negar, cancelar aprovação e confirmar entrega | Não | Sim |
| Histórico, notificações e perfil editável | Sim | Sim |
| Indicadores de itens registrados e recuperados | — | Sim, por servidor que registrou o item |

O cadastro público gera exclusivamente contas de estudante. Contas de servidor são criadas no terminal por quem administra a instalação. A escolha visual da tela inicial não concede permissões; o servidor verifica o papel registrado no banco em todas as operações protegidas.

Fluxo: item disponível → estudante envia comprovação → pedido em análise → gestão aprova ou nega. Aprovação reserva o item e nega automaticamente outros pedidos pendentes desse objeto. A gestão pode cancelar a aprovação (o objeto volta a ficar disponível) ou confirmar a entrega (o objeto fica entregue e deixa de aparecer na listagem dos estudantes). As notificações ficam no próprio site. Uma aprovação não conta como entrega. O histórico exibe pedidos negados e entregues; a lista de solicitações permite todos os estados.

## 5. Decisões sobre a modelagem

- `TCC.pdf` (17 páginas) é a referência desktop: escolha de perfil, autenticação, home, itens, detalhes, registro, solicitações, perfil. `TCC (1).pdf` (9 páginas) é a referência mobile; a última página é uma tabela sem relação aparente com a interface e não foi implementada.
- Foram mantidos os arquivos gráficos do ZIP, cores azul e branco, destaque amarelo, cartões, estrutura de tela e os textos centrais. As folhas CSS e os scripts foram unificados e reestruturados para eliminar duplicações, dimensões fixas e armazenamento local. A fonte usa Open Sans quando instalada, com fallback Arial, sem depender de Google Fonts externo.
- A navegação desktop fica no cabeçalho e a mobile no rodapé. O cadastro de estudante inclui turma, como na modelagem mobile. O acesso de servidor segue a modelagem desktop, que é mais explícita sobre permissões: o botão Registrar e os indicadores não aparecem para estudantes, inclusive no mobile.
- Foram adicionados os estados necessários de recuperação por e-mail, formulário de comprovação, data/hora real do encontro, confirmação de entrega, estado vazio, erros, histórico e notificações. Os filtros de solicitações combinam os estados presentes nos dois PDFs, incluindo Entregues. Uma foto por item, com prévia antes de publicar. Local de retirada padrão: Secretaria da escola, configurável em `.env`.
- A página de termos é uma minuta funcional, não uma política jurídica final. A escola precisa validar os termos e regras de retenção de dados antes de uso real.

## 6. Estrutura técnica

```text
Achados_e_Perdidos/
├── public/                # HTML, CSS, JS, imagens originais e ícones
│   ├── estilos/site.css   # Layout compartilhado, mobile e desktop
│   ├── scripts/app.js     # Interface, API, navegação e validações
│   ├── imagens/
│   └── *.html
├── server.py             # API HTTP, sessões, acesso, SMTP e SQLite
├── schema.sql            # Modelo relacional e índices
├── tests/test_system.py  # Teste automatizado de integração
├── .env.example          # Exemplo de configuração
├── iniciar.bat
├── criar_servidor.bat
└── README.md
```

`data/` é criado em execução e contém o banco SQLite, arquivos auxiliares do banco e a caixa de e-mails de teste. Nenhum desses arquivos é servido pela aplicação. Fotos de itens e avatares são armazenados em BLOB no banco e retornados por endpoints autenticados. As consultas SQL usam parâmetros, a senha utiliza PBKDF2-HMAC-SHA256 com salt aleatório e 600.000 iterações. Sessões ficam em cookies HttpOnly/SameSite, com validade de sete dias e tokens armazenados em hash. Alterações exigem JSON, cabeçalho de proteção contra CSRF e origem permitida. Há limitação de tentativas de autenticação e recuperação e validação de tipos/tamanhos de imagens. A aplicação não usa localStorage para persistência.

### Modelo relacional

- `users`: contas e papéis de acesso.
- `sessions`, `password_resets`: autenticação e recuperação; N:1 com usuários.
- `items`: objetos encontrados; N:1 com servidor que os registrou.
- `requests`: pedidos de retirada; N:1 com item e estudante; opcionalmente servidor que decidiu.
- `favorites`: associação N:N entre usuários e itens.
- `notifications`: atualizações de pedidos; N:1 com usuários.
- `rate_limits`: controle temporário de tentativas.

As chaves estrangeiras e índices únicos impedem solicitações ativas duplicadas e duas aprovações para o mesmo item. As mudanças de status relacionadas são feitas em transações.

## 7. Testes realizados e como reproduzir

No terminal:

```powershell
py -3 tests/test_system.py
```

O teste usa um banco temporário e um servidor local em porta livre. Valida: autenticação, bloqueio de acesso privilegiado, criação de contas, foto de item, favoritos privados, pedidos concorrentes, aprovação exclusiva, devolução, histórico de pedidos, notificações, alteração de perfil, recuperação local, invalidação de sessões, rejeição de token reutilizado e persistência após reinício. Executado com sucesso no ambiente de desenvolvimento. A sintaxe Python e JavaScript também foi verificada.

**Limitação:** a execução do teste visual automatizado em navegador foi bloqueada por política do ambiente (`ERR_BLOCKED_BY_ADMINISTRATOR`). A responsividade foi implementada por media queries, mas não foi certificada por teste visual em dispositivos reais. Para validação manual use Chrome/Edge, F12 → modo dispositivo e teste larguras de 320, 390, 768, 1024 e 1440 px. Verifique login, cadastro, home, registro de item, lista, detalhes, solicitações, perfil, histórico e notificações. Teste também em Android/iOS antes da apresentação.

## 8. Implantação e manutenção

O servidor integrado é adequado para desenvolvimento e demonstração do TCC, não foi submetido a auditoria independente, teste de carga ou revisão de produção. Para disponibilizar na escola, use HTTPS, servidor/reverse proxy de produção, limites de requisição, backup, controle de acesso à máquina, política de privacidade aprovada e configuração de e-mail válida. Aplique a restrição de contas institucionais conforme regras locais. A escola deve controlar o acesso de servidores e a exposição de fotos de objetos (especialmente documentos e dados pessoais). Faça backup da pasta `data/` com o servidor parado ou use o mecanismo de backup do SQLite para banco em execução. Não publique `.env`, banco ou e-mails de teste.

O código original continha credenciais em texto puro no JavaScript. Essas credenciais foram removidas do projeto entregue. Caso sejam reais, altere-as nos serviços em que foram usadas e remova-as também do histórico de repositórios compartilhados. Os dados antigos de localStorage não foram importados automaticamente.
