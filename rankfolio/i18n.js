'use strict';

const rankfolioTranslations = new Map(`
Markets|Mercados
Watchlists|Listas de acompanhamento
Stock Watchlist|Lista de ações
Signals|Sinais
Signals & performance|Sinais e desempenho
Account|Conta
V2 portfolio risk manager|Gerenciador de risco da carteira V2
Per trade|Por operação
Maximum capital exposure|Exposição máxima de capital
Maximum positions and pending buys|Máximo de posições e compras pendentes
Cash-only, price-capped V2 entries.|Entradas V2 com dinheiro disponível e preço limitado.
Edit V2 risk limits|Editar limites de risco V2
Saved order size · other strategies|Tamanho de ordem salvo · outras estratégias
Portfolio risk manager · all live strategies|Gerenciador de risco da carteira · todas as estratégias reais
Portfolio sizing active|Dimensionamento por carteira ativo
Standard order sizing active|Dimensionamento padrão ativo
Maximum combined capital exposure|Exposição máxima de capital total
Maximum combined positions and pending buys|Máximo total de posições e compras pendentes
Edit portfolio risk limits|Editar limites de risco da carteira
Saved standard order size|Tamanho padrão salvo
Schwab Connection Manager|Gerenciador de conexão Schwab
Estimated authorization remaining|Tempo estimado restante da autorização
Estimated renewal deadline|Prazo estimado de renovação
Last access-token refresh|Última atualização do token de acesso
Last verified account read|Última verificação da conta
Reauthorization required|Nova autorização necessária
Renew Schwab authorization|Renovar autorização Schwab
Schwab renewal reminder|Lembrete de renovação Schwab
Schwab connection restored|Conexão Schwab restaurada
Account & settings|Conta e configurações
Schwab portfolio & orders|Carteira e ordens Schwab
Schwab market data & fundamentals|Dados de mercado e fundamentos Schwab
Schwab quote details|Detalhes da cotação Schwab
V3 strategy research|Pesquisa da estratégia V3
V3 · Advanced composite|V3 · Composto avançado
Simulation enabled|Simulação ativada
Simulation disabled · saved results remain visible|Simulação desativada · resultados salvos permanecem visíveis
Connect Schwab to view your private V3 scorecard|Conecte a Schwab para ver seu histórico privado V3
V3 scorecard data is temporarily unavailable|Os dados do histórico V3 estão temporariamente indisponíveis
Loading private V3 scorecard…|Carregando histórico privado V3…
Private Schwab paper trading|Simulação privada com dados da Schwab
V3 trading settings|Configurações de negociação V3
V1 and V2 use their published confirmation rules. V3 uses a 75+ composite and verified Schwab bid-ask liquidity. Positions and returns are modeled, not brokerage fills|V1 e V2 usam suas regras de confirmação publicadas. V3 usa nota composta de 75+ e liquidez de compra e venda verificada pela Schwab. As posições e retornos são simulados, não execuções reais
Insufficient fresh evidence|Dados recentes insuficientes

Trading settings|Configurações de negociação
Broker disconnected · Live orders unavailable|Corretora desconectada · Ordens reais indisponíveis
Size each order by|Dimensionar cada ordem por
Investment dollars (USD)|Valor investido (USD)
Whole shares|Quantidade de ações
Number of shares|Número de ações
Amount per order (USD)|Valor por ordem (USD)
Stock symbols, separated by commas|Símbolos das ações, separados por vírgulas
Eligible sectors|Setores elegíveis
Request live trading|Solicitar negociação real
Save trading settings|Salvar configurações de negociação
Trading settings saved.|Configurações de negociação salvas.
Matching confirmed entries|Entradas confirmadas que correspondem aos filtros
A confirmed entry must match a selected symbol or sector. An empty filter qualifies no stocks.|Uma entrada confirmada deve corresponder a um símbolo ou setor selecionado. Sem filtros selecionados, nenhuma ação se qualifica.
Preferences are saved on this device. Broker authorization is required for execution.|As preferências são salvas neste dispositivo. A execução exige autorização da corretora.
Realized profit|Lucro realizado
Open P/L|Resultado em aberto
Combined P/L|Resultado total
Shortest time open|Menor tempo em aberto
Longest time open|Maior tempo em aberto
Sample size|Tamanho da amostra
Filled orders|Ordens executadas
filled orders|ordens executadas
Skipped while stock was open|Ignorado enquanto havia posição aberta
Trade price|Preço de entrada
Profit exit price|Preço de saída com lucro
1% profit exit price|Preço de saída para lucro de 1%
Time opened|Horário de entrada
Time closed|Horário de saída
Order duration|Duração da ordem
Closed orders|Ordens encerradas
Net return|Retorno líquido
No orders have closed at the profit target yet|Nenhuma ordem atingiu a meta de lucro
Share of closed orders with a positive return after estimated costs. Open orders are excluded|Percentual de ordens encerradas com retorno positivo após custos estimados. Ordens abertas ficam de fora
Share of filled orders that have reached their profit target so far. Open orders remain in the denominator|Percentual de ordens executadas que atingiram a meta de lucro. Ordens abertas continuam na base de cálculo
Average return on closed orders after estimated costs|Retorno médio das ordens encerradas após custos estimados
Published signals in this view, including signals skipped while a position in the same stock was open|Sinais publicados nesta visão, incluindo os ignorados quando já havia posição aberta na ação
Filled orders with profit targets still outstanding|Ordens executadas com metas de lucro ainda pendentes
Net modeled profit from orders that reached the target. Dollar amounts assume $10,000 per filled order|Lucro líquido simulado de ordens que atingiram a meta. Os valores usam US$ 10.000 por ordem executada
Net mark-to-market profit or loss on open orders, including estimated exit costs. Dollar amounts assume $10,000 per filled order|Lucro ou prejuízo líquido a mercado das ordens abertas, incluindo custos estimados de saída. Os valores usam US$ 10.000 por ordem executada
Realized profit plus open P/L. Portfolio return uses $10,000 allocated to each filled order, without reinvesting|Lucro realizado mais o resultado em aberto. O retorno usa US$ 10.000 por ordem executada, sem reinvestimento
Elapsed time from entry to the fastest profitable exit. Closed orders are listed from shortest to longest|Tempo entre a entrada e a saída lucrativa mais rápida. As ordens encerradas aparecem da menor para a maior duração
Elapsed time from entry to the slowest profitable exit. Closed orders are listed from longest to shortest|Tempo entre a entrada e a saída lucrativa mais demorada. As ordens encerradas aparecem da maior para a menor duração
Each stock can have one open order per view. Orders at a new 52-week high target a 1% net gain. Other orders use 14-day ATR capped below nearby daily resistance, with at least 1.5× estimated reward to risk. Orders stay open until their profit target is reached. The weekly target remains an entry-planning reference|Cada ação pode ter uma ordem aberta por visão. Novas máximas de 52 semanas têm meta de ganho líquido de 1%. Outras ordens usam ATR de 14 dias, limitado abaixo da resistência diária próxima, com retorno estimado de pelo menos 1,5 vez o risco. As ordens seguem abertas até atingir sua meta. A meta semanal continua sendo uma referência para a entrada
This is a profit-only model. The closed-order win rate excludes all open positions, including positions with unrealized losses|A simulação só encerra com lucro. A taxa de acerto exclui todas as posições abertas, inclusive com perdas não realizadas
Estimated round-trip costs|Custos estimados de entrada e saída
Legacy loss-closed orders removed at reset|Ordens antigas encerradas com perda removidas na reinicialização
Latest modeled price|Último preço simulado
Price as of|Horário do preço
No stock orders contribute to this tile yet|Nenhuma ordem de ação compõe este indicador ainda
Exit strategy|Estratégia de saída
New 52-week high · 1% net|Nova máxima de 52 semanas · 1% líquido
Daily ATR and resistance|ATR e resistência diária
Daily target did not qualify|Meta diária não atingiu os critérios
Previous exit rule|Regra de saída anterior
Awaiting daily price history|Aguardando histórico diário de preços
Prior 52-week high|Máxima anterior de 52 semanas
Daily resistance|Resistência diária
14-day ATR|ATR de 14 dias
POSITION OPEN|POSIÇÃO ABERTA
A modeled position is open. New entry signals resume after it closes successfully|Há uma posição simulada aberta. Novos sinais de entrada voltam após o encerramento com sucesso
Waiting for position status|Aguardando o status da posição
Waiting for a new breakout after the position closed|Aguardando um novo rompimento após o encerramento da posição
Actual exit price|Preço efetivo de saída
Published signals eligible for a modeled entry in this view|Sinais publicados elegíveis para entrada simulada nesta visão
Signal Scorecard|Histórico de sinais
Scorecard|Histórico
Published entries and modeled outcomes|Entradas publicadas e resultados simulados
Scorecard views|Visões do histórico de sinais
Modeled signals|Sinais simulados
Private paper trading|Simulação privada
Target-only win rate|Taxa de acerto com encerramento por meta
V2 · Six timeframes|V2 · Seis períodos
Research monitors|Monitores de pesquisa
Show more trades|Mostrar mais operações
Live-tracked signals|Sinais acompanhados ao vivo
70+ comparison|Comparação com 70+
Historical backtest|Teste histórico
Awaiting entry price|Aguardando preço de entrada
Open trade|Operação aberta
Target hit|Alvo atingido
Breakout invalidated|Rompimento invalidado
Review date exit|Saída na data de revisão
Outside entry range|Fora da faixa de entrada
Incomplete price data|Dados de preço incompletos
Refresh scorecard|Atualizar histórico
Connect Schwab stock prices|Conectar preços de ações da Schwab
Reconnect Schwab stock prices|Reconectar preços de ações da Schwab
Renew Schwab authorization|Renovar autorização da Schwab
Schwab price|Preço da Schwab
Waiting for Schwab quote|Aguardando cotação da Schwab
Schwab quotes are unavailable|Cotações da Schwab indisponíveis
Schwab · Quote timestamp unavailable|Schwab · Horário da cotação indisponível
Schwab · Real-time entitlement|Schwab · Acesso em tempo real
Schwab · Entitlement unverified|Schwab · Acesso não verificado
Quote older than 2 min|Cotação com mais de 2 min
View live Schwab quote|Ver cotação da Schwab em tempo real
Open private Schwab replay|Abrir simulação privada com dados da Schwab
Loading signal scorecard…|Carregando histórico de sinais…
Scorecard data is not available yet|Os dados do histórico ainda não estão disponíveis
Win rate|Taxa de acerto
Target-hit rate|Taxa de alvos atingidos
Average net return|Retorno líquido médio
closed trades with a target|operações encerradas com alvo
closed trades|operações encerradas
Signal sample|Total de sinais
Open trades|Operações abertas
A 70+ comparison uses the first qualifying breakout for each rule independently. It can include the same breakout as the 75+ group|A comparação usa o primeiro rompimento elegível para cada regra. Os grupos 70+ e 75+ podem incluir o mesmo rompimento
Historical replay of archived alerts. Entry rules changed during this period|Simulação histórica de alertas arquivados. As regras de entrada mudaram durante o período
The weekly, daily and hourly grades must each reach 75. Outcomes are simulated from market prices|As notas semanal, diária e horária precisam atingir 75. Os resultados são simulados a partir de preços de mercado
Compare 75+ and 70+ rules|Comparar as regras 75+ e 70+
Tracking since|Acompanhamento desde
Rule|Regra
Signals|Sinais
Mark to market|Marcação a mercado
Signal outcomes|Resultados dos sinais
Published|Publicado
Technical scores|Notas técnicas
First modeled entry|Primeira entrada simulada
Weekly target|Alvo semanal
Outcome after costs|Resultado após custos
No signals in this view yet|Ainda não há sinais nesta visão
Show more signals|Mostrar mais sinais
How outcomes are measured|Como os resultados são calculados
The modeled entry uses the first regular-session five-minute bar opening after publication. Exits use the target, the next bar open after a 15-minute close below the breakout level, or the close of the fifth following trading session. Trades with unavailable prices or entries outside the target-to-invalidation range are excluded from closed-trade statistics|A entrada simulada usa a abertura do primeiro candle de cinco minutos no pregão após a publicação. A saída ocorre no alvo, na abertura após um candle de 15 minutos fechar abaixo do rompimento, ou no fechamento do quinto pregão seguinte. As estatísticas de operações encerradas excluem casos sem preço ou com entrada fora da faixa entre o alvo e a invalidação
Win rate counts closed trades with a positive net return. Target-hit rate uses only closed trades with a target. Each modeled round trip includes|A taxa de acerto considera operações encerradas com retorno líquido positivo. A taxa de alvos considera apenas operações encerradas com alvo. Cada operação simulada inclui
basis points in estimated costs. Open trades show a mark-to-market return|pontos-base de custos estimados. Operações abertas mostram o retorno marcado a mercado
The latest update could not load. Showing the last available scorecard|Falha na atualização. Exibindo o último histórico disponível
RankFolio · Top Stocks Today|RankFolio · Destaques de hoje
Top Stocks Today|Destaques de hoje
Top Stocks|Destaques
Futures|Futuros
Currency|Câmbio
Watchlist|Lista de acompanhamento
ETF Watchlist|Lista de ETFs
ETF watchlist|lista de ETFs
watchlist|lista de acompanhamento
Changes|Alterações
Settings|Configurações
Main navigation|Navegação principal
Company snapshot|Resumo da empresa
Back to rankings|Voltar ao ranking
Watchlist asset counts|Total de ativos na lista
Market Leaders|Líderes de mercado
Recession Resilience|Resiliência à recessão
Profit Potential|Potencial de lucro
Market|Líderes de
Leaders|mercado
Recession|Resiliência à
Resilience|recessão
Profit|Potencial de
Potential|lucro
Overview|Visão geral
Business Summary|Resumo da empresa
Company views|Visões da empresa
What the company does|O que a empresa faz
A business description is currently unavailable|A descrição da empresa está indisponível
Business segments|Segmentos de negócio
Employees|Funcionários
Headquarters|Sede
Founded|Fundação
First traded|Primeira negociação em bolsa
Founders|Fundadores
Industry|Indústria
Top Sectors|Principais setores
Sectors|Setores
Compare the highest-ranked stocks in each sector.|Compare as ações mais bem classificadas de cada setor.
Rank by|Classificar por
Sector rankings|Classificação dos setores
Average price return · stocks with data|Retorno médio do preço · ações com dados
Sector holdings|Ações do setor
Stock returns by period|Retornos das ações por período
How sector returns are calculated|Como os retornos dos setores são calculados
Each sector uses up to five tracked stocks ranked by Market Leaders. Returns are cumulative price changes, excluding dividends. Each stock with data has the same weight. The number beside each result shows how many holdings contributed.|Cada setor usa até cinco ações monitoradas, conforme a classificação em Líderes de Mercado. Os retornos são variações acumuladas de preço, sem dividendos. Cada ação com dados tem o mesmo peso. O número ao lado de cada resultado indica quantas ações entraram no cálculo.
The week uses five trading sessions. The 5-, 10- and 20-year periods use the last available monthly close at or before the anniversary. The holdings are selected from the current rankings across all periods.|A semana considera cinco pregões. Os períodos de 5, 10 e 20 anos usam o último fechamento mensal disponível até a data de aniversário. A composição segue a classificação atual em todos os períodos.
Week · 5 trading days|Semana · 5 pregões
1 month|1 mês
Year to date|No ano
1 year|1 ano
Market session|Pregão
Latest quote|Cotação mais recente
Closing prices|Preços de fechamento
Sector price history is unavailable.|Histórico de preços dos setores indisponível.
Loading sector performance…|Carregando o desempenho dos setores…
Sector data could not load.|Não foi possível carregar os dados dos setores.
Sector|Setor
Top sector|Setor principal
Technology|Tecnologia
Information Technology|Tecnologia da informação
Communication Services|Serviços de comunicação
Consumer Cyclical|Consumo cíclico
Consumer Defensive|Consumo defensivo
Consumer Discretionary|Consumo discricionário
Consumer Staples|Consumo básico
Financials|Setor financeiro
Financial Services|Serviços financeiros
Health Care|Saúde
Healthcare|Saúde
Industrials|Indústria
Basic Materials|Materiais básicos
Materials|Materiais
Real Estate|Mercado imobiliário
Energy|Energia
Utilities|Serviços essenciais
Unclassified|Sem classificação
All sectors|Todos os setores
All categories|Todas as categorias
ETF category|Categoria de ETF
Search stocks, e.g. MSFT|Buscar ações, ex. MSFT
Search ETFs, e.g. SPY|Buscar ETFs, ex. SPY
Search stocks|Buscar ações
Search ETFs|Buscar ETFs
Search watchlist|Buscar na lista
Search your watchlist|Buscar na sua lista
Ticker or company|Código ou empresa
Ticker|Código
Ticker · A–Z|Código · A–Z
Sort by|Ordenar por
Model score|Nota do modelo
Technical grade|Nota técnica
All technical grades|Todas as notas técnicas
Above 85 (86–100)|Acima de 85 (86–100)
Strong Buy (85–100)|Compra forte (85–100)
Buy (70–84)|Compra (70–84)
Watch / Neutral (31–69)|Observação / Neutro (31–69)
Sell (16–30)|Venda (16–30)
Strong Sell (0–15)|Venda forte (0–15)
Technical grade unavailable|Nota técnica indisponível
Technical grade filtering and sorting use the score displayed on each stock card for your selected timeframes|A filtragem e a ordenação por nota técnica usam a nota exibida em cada cartão de ação para os prazos selecionados
Daily return|Retorno diário
highest first|maior primeiro
lowest first|menor primeiro
latest first|mais recente primeiro
earliest first|mais antigo primeiro
Highest new grade|Maior nota nova
Lowest new grade|Menor nota nova
Largest score increases|Maiores altas de nota
Largest score decreases|Maiores quedas de nota
Newest first|Mais recentes primeiro
Oldest first|Mais antigos primeiro
Show more stocks|Mostrar mais ações
Show more ETFs|Mostrar mais ETFs
Show more changes|Mostrar mais alterações
Show more holdings|Mostrar mais posições
No stocks match these filters|Nenhuma ação corresponde aos filtros
No ETFs match these filters|Nenhum ETF corresponde aos filtros
Loading MarketScope rankings…|Carregando rankings do MarketScope…
Rankings could not load. Reload to try again|Falha ao carregar os rankings. Recarregue a página
How stocks are ranked|Como as ações são classificadas
About ETF data|Sobre os dados de ETFs
Ranking driver|Fator do ranking
Ranking data as of|Dados do ranking de
Ranking changes|Alterações no ranking
Ranking change history|Histórico de alterações no ranking
All-sector model ranks · Baseline|Posições no modelo para todos os setores · Referência
Latest observation|Observação mais recente
Newest recorded observation|Registro mais recente
No recorded baseline yet|Ainda não há referência registrada
Outside this model selection|Fora da seleção deste modelo
No completed MarketScope run is available for this ranking|Nenhuma execução concluída do MarketScope está disponível para este ranking
No matching changes between recorded observations|Nenhuma alteração correspondente entre os registros
Loading recorded ranking changes…|Carregando alterações registradas no ranking…
Reload change history|Recarregar histórico de alterações
Change type|Tipo de alteração
Added|Adicionada
Removed|Removida
Rank changed|Posição alterada
All changes|Todas as alterações
Show|Mostrar
Select a ranked stock to view its snapshot|Selecione uma ação do ranking para ver o resumo
Asset type|Tipo de ativo
Stocks|Ações
Save|Salvar
Saved|Salvo
Remove|Remover
Save a stock or futures contract with its bookmark to see it here|Use o marcador para salvar uma ação ou contrato futuro nesta lista
Save an ETF with its bookmark to see it here, or clear your filters|Use o marcador para salvar um ETF nesta lista ou limpe os filtros
Market cap|Valor de mercado
Current price|Preço atual
Snapshot price|Preço de referência
Previous close|Fechamento anterior
previous close|fechamento anterior
Today’s close|Fechamento de hoje
Closing price|Preço de fechamento
Closing change|Variação no fechamento
Latest close|Último fechamento
Latest completed session|Última sessão concluída
Day change|Variação diária
1D total return|Retorno total em 1 dia
Annual returns & CAGR|Retornos anuais e CAGR
Annualized return (CAGR)|Retorno anualizado (CAGR)
Annualized price change|Variação anualizada de preço
10-year return (CAGR)|Retorno em 10 anos (CAGR)
Calendar-year total returns|Retornos totais por ano-calendário
Calendar-year price changes|Variações de preço por ano-calendário
Calendar-year exchange-rate changes|Variações cambiais por ano-calendário
Calendar-year history unavailable|Histórico anual indisponível
Latest completed year|Último ano concluído
through Dec|até dez.
prior year-end close|fechamento do ano anterior
annual total return includes distributions|o retorno total anual inclui os proventos
Insufficient history for this period|Histórico insuficiente para este período
Price chart for|Gráfico de preços de
Price chart period|Período do gráfico
Explore historical prices|Explorar preços históricos
Loading price history…|Carregando histórico de preços…
Retry price history|Tentar carregar o histórico novamente
Price history unavailable for this period|Histórico de preços indisponível neste período
History unavailable for this period|Histórico indisponível neste período
Daily closes · available listing history|Fechamentos diários · histórico disponível
Monthly closes · up to 20 years of available history|Fechamentos mensais · até 20 anos de histórico disponível
Observed monthly closes|Fechamentos mensais observados
Observed chart closes|Fechamentos observados no gráfico
first chart price|primeiro preço do gráfico
10 years|10 anos
20 years|20 anos
5 years|5 anos
5 days|5 dias
7 days|7 dias
14 days|14 dias
30 days|30 dias
Day|Dia
Week|Semana
Month|Mês
Year|Ano
Week of|Semana de
Weekly price ranges|Faixas semanais de preço
Weekly trading ranges|Faixas semanais de negociação
Ten weekly trading ranges|Dez faixas semanais de negociação
Weekly ranges unavailable|Faixas semanais indisponíveis
Weekly price swings|Oscilações semanais de preço
Completed weekly range history is unavailable|Histórico de faixas semanais concluídas indisponível
Average weekly range|Amplitude média semanal
High − low|Máxima − mínima
Median range|Amplitude mediana
Prices through|Preços até
Session high|Máxima da sessão
Session low|Mínima da sessão
Historical drawdown|Queda histórica desde o pico
Historical drawdown inputs|Dados da queda histórica
No decline recorded|Nenhuma queda registrada
Trough|Fundo
Peak|Pico
Recovery|Recuperação
Throughout period|Ao longo do período
Historical|Histórico
Low|Mínima
High|Máxima
Open|Abertura
Close|Fechar
Closed|Encerrado
From|De
To|Para
Start|Início
End|Fim
Amount|Valor
Analyst ratings|Recomendações de analistas
Analyst price targets|Preços-alvo de analistas
Low target|Alvo mínimo
Average target|Alvo médio
High target|Alvo máximo
Avg. target upside|Potencial de alta até o alvo médio
Price − low target|Preço − alvo mínimo
Most recent rating update|Atualização mais recente da recomendação
Most recent target update|Atualização mais recente do preço-alvo
Not Rated|Sem recomendação
Hold / Neutral|Manter / Neutro
Strong Buy|Compra forte
Strong Sell|Venda forte
Buy|Compra
Sell|Venda
BUY|COMPRA
SELL|VENDA
Neutral|Neutro
Watch / Neutral|Observação / Neutro
Awaiting model run|Aguardando execução do modelo
Earnings date|Data do balanço
Earnings calendar|Calendário de resultados
Upcoming earnings|Próximos resultados
Next earnings|Próximos resultados
Next earnings date|Data do próximo balanço
Reported|Divulgado
Estimated|Estimado
Confirmed|Confirmado
Scheduled|Agendado
Most recent calendar check|Verificação mais recente do calendário
Most recent successful profile check|Última consulta bem-sucedida ao perfil
Date unavailable|Data indisponível
Revenue|Receita
total revenue|receita total
Net income|Lucro líquido
net income|lucro líquido
Total assets|Ativos totais
Fund assets|Patrimônio do fundo
Fund family|Gestora do fundo
Reported year-over-year change|Variação anual divulgada
More financials & methodology|Mais dados financeiros e metodologia
Snapshot updated|Resumo atualizado em
Snapshot created|Resumo criado em
Dividend|Dividendo
Dividend yield|Rendimento de dividendos
Distribution yield|Rendimento de distribuições
Dividend frequency|Frequência dos dividendos
Dividend per share|Dividendo por ação
Dividend ex-date|Data ex-dividendo
Dividend payment date|Data de pagamento do dividendo
Next ex-date|Próxima data ex-dividendo
Last ex-date|Última data ex-dividendo
Payment date|Data de pagamento
Distribution|Distribuição
No dividend|Sem dividendos
No distribution|Sem distribuições
Frequency unconfirmed|Frequência a confirmar
Annual|Anual
Semiannual|Semestral
Quarterly|Trimestral
Monthly|Mensal
None|Nenhum
Historical payout|Pagamento histórico
per share|por ação
Latest trailing payout data through|Dados recentes de pagamentos até
Cash distributions over the past 12 months divided by the snapshot price|Distribuições em dinheiro dos últimos 12 meses divididas pelo preço de referência
Distribution yield reported by Yahoo Finance|Rendimento de distribuições informado pelo Yahoo Finance
ETF catalog|Catálogo de ETFs
Catalog published|Catálogo publicado
ETF catalog unavailable. Refresh to retry|Catálogo de ETFs indisponível. Atualize para tentar novamente
Loading the Yahoo Finance ETF catalog…|Carregando o catálogo de ETFs do Yahoo Finance…
USD ETFs · Yahoo Finance|ETFs em USD · Yahoo Finance
Holdings|Posições
Holding|Posição
Weight|Peso
Loading holdings…|Carregando posições…
Holdings data is unavailable|Dados de posições indisponíveis
Latest dated holdings snapshot|Carteira mais recente com data registrada
More holdings from Stock Analysis|Mais posições via Stock Analysis
Stock Analysis · Holdings|Stock Analysis · Posições
Yahoo Finance · Top holdings|Yahoo Finance · Principais posições
published holdings|posições publicadas
Currency conversion|Conversão de moedas
Exchange rates and price history|Taxas de câmbio e histórico de preços
Swap currencies|Inverter moedas
Awaiting a currency quote|Aguardando cotação de câmbio
Same currency · 1 to 1|Mesma moeda · proporção de 1 para 1
Daily reference|Referência diária
Fixed rate|Taxa fixa
Provider’s daily update|Atualização diária do provedor
Exchange rate unavailable|Taxa de câmbio indisponível
Exchange rate range|Faixa da taxa de câmbio
Loading exchange rate history…|Carregando histórico de câmbio…
Loading calendar-year exchange rates…|Carregando taxas de câmbio anuais…
Price history unavailable for this pair and period|Histórico de preços indisponível para este par e período
Index futures|Futuros de índices
Contract details|Detalhes do contrato
View contract quote ↗|Ver cotação do contrato ↗
One index point is worth|Um ponto do índice vale
per E-mini contract|por contrato E-mini
per long contract|por contrato comprado
Newest contract quote loaded|Cotação mais recente do contrato carregada
Historical changes track the front-month price series across contract rolls. Actual trade results depend on entry, exit and roll prices|As variações históricas usam a série do contrato de vencimento mais próximo, com rolagens. O resultado das operações depende dos preços de entrada, saída e rolagem
Quotes may be delayed|Cotações podem estar atrasadas
Delayed quote|Cotação atrasada
Regular session · May be delayed|Sessão regular · pode haver atraso
ET · regular-session quote · May be delayed|Horário de Nova York · cotação da sessão regular · pode haver atraso
Outside market hours|Fora do horário de negociação
Market snapshot|Resumo de mercado
Refresh Historical Data & Rankings|Atualizar histórico e classificações
Historical refresh queued…|Atualização histórica na fila…
Current · awaiting market close|Atual · aguardando fechamento do mercado
Calendar verification pending|Aguardando verificação do calendário
Awaiting publication|Aguardando publicação
Refresh queued / processing|Atualização na fila / em processamento
Intraday source · awaiting close|Fonte intradiária · aguardando fechamento
Needs refresh|Precisa atualizar
Stale|Desatualizado
Current|Atual
Partial coverage|Cobertura parcial
MarketScope snapshot|Dados do MarketScope
Yahoo Finance snapshot|Dados do Yahoo Finance
Stock quotes|Cotações de ações
ETF quotes|Cotações de ETFs
Futures quotes|Cotações de futuros
Quote check|Verificação de cotação
Latest quote checked for|Cotação mais recente verificada para
Newest quote loaded on this device|Cotação mais recente carregada neste dispositivo
Close entry details|Fechar detalhes da entrada
Close signals|Fechar sinais
Entry status|Status da entrada
All entry statuses|Todos os status de entrada
Entry Tracker|Monitor de entradas
Entry Confirmed|Entrada confirmada
Entry confirmed|Entrada confirmada
ENTRY CONFIRMED|ENTRADA CONFIRMADA
Watch Entry|Entrada em observação
Watch entry|Entrada em observação
WATCH ENTRY|ENTRADA EM OBSERVAÇÃO
NO ENTRY SETUP|SEM SINAL DE ENTRADA
DATA PENDING|DADOS PENDENTES
Data pending|Dados pendentes
Data unavailable|Dados indisponíveis
Entry data is unavailable|Dados de entrada indisponíveis
Entry filters will show stocks after the first entry scan is published|Os filtros mostrarão ações após a publicação da primeira análise de entradas
No stocks match this entry filter in the latest published scan|Nenhuma ação corresponde ao filtro na última análise publicada
Current entries could not refresh|Falha ao atualizar as entradas atuais
Loading entries…|Carregando entradas…
Refresh entries|Atualizar entradas
Recent confirmations|Confirmações recentes
Recent confirmations could not load|Falha ao carregar confirmações recentes
Recent confirmations are retained for about 24 hours|As confirmações recentes ficam disponíveis por cerca de 24 horas
Loading recent confirmations…|Carregando confirmações recentes…
No confirmations in the past 24 hours for the selected sector|Nenhuma confirmação nas últimas 24 horas para o setor selecionado
No confirmations recorded in the past 24 hours|Nenhuma confirmação nas últimas 24 horas
No current stocks in this status for the selected sector|Nenhuma ação com este status no setor selecionado
No current stocks in this status|Nenhuma ação com este status
entry setup|configuração de entrada
Entry level|Nível de entrada
Bar available|Candle disponível
Bar closed|Fechamento do candle
Conditions|Condições
Passed|Atendida
Pending|Pendente
No grade|Sem nota
Why this status|Motivo do status
What’s missing|O que falta
All entry conditions are met|Todas as condições de entrada foram atendidas
15M breakout at|Rompimento no gráfico de 15 min às
Breakout failed at|Rompimento falhou às
Breakout close|Fechamento do rompimento
Breakout invalidation|Invalidação do rompimento
Waiting for the latest 15M entry data|Aguardando os dados mais recentes de entrada no gráfico de 15 min
Need 20 prior complete 15M candles and a complete trigger candle|São necessários 20 candles anteriores completos de 15 min e um candle de gatilho completo
Need a closed 15M candle above|É necessário um fechamento de 15 min acima de
Need a confirmed 15M breakout|É necessário confirmar o rompimento no gráfico de 15 min
A 15M candle closed back below the prior breakout level of|Um candle de 15 min voltou a fechar abaixo do nível de rompimento anterior de
A 15M breakout is holding; higher-timeframe confirmation is pending|O rompimento de 15 min continua válido; falta confirmar nos prazos maiores
The weekly grade is below Buy (70+)|A nota semanal está abaixo da faixa de Compra (70+)
The weekly grade is bullish; the entry conditions below are still pending|A nota semanal indica alta; ainda faltam condições para a entrada
The 1W, 1D and 1H scores are all|As notas semanal, diária e horária são de
or higher, and the 15M breakout is holding|ou mais, e o rompimento de 15 min continua válido
score needs|precisa de nota de pelo menos
or higher · currently|· nota atual
grade needs its latest completed bar|aguarda o último candle concluído
Highest price of the prior 20 complete 15M candles. A breakout keeps its original level through the session. Updates with the published market scan|Maior preço dos 20 candles anteriores completos de 15 min. O rompimento mantém seu nível original durante a sessão. Os dados são atualizados quando a análise de mercado é publicada
Saved weekly exit plan|Plano de saída semanal salvo
Saved daily exit plan|Plano de saída diária salvo
Daily exit target|Alvo diário de saída
No qualifying daily exit target|Nenhum alvo diário de saída elegível
Daily signal target|Alvo diário do sinal
Outcome reason|Motivo do resultado
No confirmations recorded in this view|Nenhuma confirmação registrada nesta visão
Weekly exit target|Alvo semanal de saída
Last weekly exit target|Último alvo semanal de saída
No qualifying weekly exit target|Nenhum alvo semanal de saída elegível
Last confirmation: no qualifying weekly target|Última confirmação: nenhum alvo semanal elegível
Review by|Revisar até
Reference close|Fechamento de referência
estimated reward to risk|de retorno estimado sobre o risco
Invalidation|Invalidação
Target uses one 14-week ATR above the confirmation close, capped just below the nearest high from the past 13 completed weeks. The plan is saved at confirmation|O alvo usa um ATR de 14 semanas acima do fechamento de confirmação, limitado a um preço logo abaixo da máxima mais próxima das últimas 13 semanas concluídas. O plano é salvo na confirmação
Insufficient weekly price history or no price cushion above the breakout|Histórico semanal insuficiente ou margem de preço insuficiente acima do rompimento
The weekly target offers less than 1.5× the downside to the breakout level|O retorno até o alvo semanal é inferior a 1,5× o risco até o nível de rompimento
Settings views|Seções das configurações
Signal monitoring, device notifications and data updates|Monitoramento de sinais, notificações no dispositivo e atualizações de dados
Signal notifications|Notificações de sinais
Alert me for|Receber alertas de
Neutral to Buy or Strong Buy|De Neutro para Compra ou Compra forte
Any technical grade change|Qualquer alteração de nota técnica
Buy or Strong Buy only|Somente Compra ou Compra forte
Sell or Strong Sell only|Somente Venda ou Venda forte
Allow multiple signals per stock per day|Permitir vários sinais por ação no mesmo dia
Notify me when there are no matching changes|Avisar quando não houver alterações correspondentes
Technical grade timeframes|Prazos da nota técnica
Select all|Selecionar todos
Signal Engine Monitor|Monitor de sinais
Engine status|Status do monitor
Stocks monitored|Ações monitoradas
Last successful scan|Última análise bem-sucedida
Last scan|Última análise
Next scheduled scan|Próxima análise agendada
Market data, last scan|Dados de mercado na última análise
Notification service|Serviço de notificações
Failed notifications|Falhas de notificação
Send test notification|Enviar notificação de teste
Test notification|Notificação de teste
Test submitted to your device|Teste enviado ao seu dispositivo
Enable device notifications|Ativar notificações no dispositivo
Disable device notifications|Desativar notificações no dispositivo
Device alerts enabled for all tracked stocks|Alertas ativados para todas as ações monitoradas
Device alerts disabled|Alertas desativados
Allow notifications in device settings to receive alerts|Permita notificações nas configurações do dispositivo para receber alertas
Device subscription expired|Inscrição do dispositivo expirada
For iPhone alerts, add RankFolio to your Home Screen and open it there|Para receber alertas no iPhone, adicione o RankFolio à Tela de Início e abra o app por lá
Push service unavailable|Serviço de notificações indisponível
Could not sync notification settings. Reopen Settings to retry|Falha ao sincronizar as notificações. Abra as configurações novamente
The notification service could not complete this request|O serviço de notificações não conseguiu concluir a solicitação
Run scanner now ↗|Executar análise agora ↗
On GitHub, select Run workflow while signed into an account with repository access|No GitHub, entre com uma conta com acesso ao repositório e selecione Run workflow
Refresh|Atualizar
Retry|Tentar novamente
Checking|Verificando
Configured|Configurado
Connected|Conectado
Unavailable|Indisponível
Ready|Pronto
Rate limited|Limite de consultas atingido
Partial coverage|Cobertura parcial
Scan delayed|Análise atrasada
Awaiting scan|Aguardando análise
Awaiting scan data|Aguardando dados da análise
Awaiting published scan status|Aguardando o status da análise publicada
Latest scan|Última análise
Latest successful market scan|Última análise de mercado bem-sucedida
Recent scan completed|Análise recente concluída
Scan could not get data|A análise não conseguiu obter dados
Loading scan results…|Carregando resultados da análise…
Loading technical grade changes…|Carregando alterações de nota técnica…
Technical Grade Changes|Alterações de notas técnicas
Grade change history could not load|Falha ao carregar o histórico de notas
Refresh changes|Atualizar alterações
Show all recent changes|Mostrar todas as alterações recentes
No changes match your settings for this period|Nenhuma alteração corresponde às configurações neste período
No changes matched your settings among scanned stocks|Nenhuma alteração nas ações analisadas correspondeu às suas configurações
No matching changes from|Nenhuma alteração correspondente desde
No matching stocks|Nenhuma ação correspondente
Scan window around|Janela de análise em torno de
signals today|sinais de hoje
BUY signals today|Sinais de compra de hoje
SELL signals today|Sinais de venda de hoje
Checking signals…|Verificando sinais…
Checking signals|Verificando sinais
Trade signals|Sinais de negociação
Signal criteria|Critérios do sinal
Signal history|Histórico de sinais
No active signal|Nenhum sinal ativo
Active signal|Sinal ativo
No qualifying signal in this window|Nenhum sinal elegível nesta janela
Signal data unavailable|Dados de sinal indisponíveis
Signals unavailable|Sinais indisponíveis
Limited signal data|Dados de sinal limitados
Archived trigger prices|Preços de gatilho arquivados
Stock details haven’t been published for this scan|Os detalhes da ação ainda não foram publicados para esta análise
Stock details unavailable|Detalhes da ação indisponíveis
Technical setup|Configuração técnica
Technical grade · Awaiting data|Nota técnica · aguardando dados
selected timeframes scored|prazos selecionados com nota
Support and resistance|Suporte e resistência
Relative volume|Volume relativo
Relative strength index|Índice de força relativa
Stochastic RSI|IFR estocástico
Bollinger Bands|Bandas de Bollinger
Exponential moving average spread (%)|Diferença entre médias móveis exponenciais (%)
Moving average convergence/divergence histogram|Histograma MACD
Position in recent range|Posição na faixa recente
Covered Call|Venda coberta de opção de compra
Covered Call score|Nota da venda coberta
Cash-Secured Put|Venda de opção de venda com garantia em dinheiro
Cash-Secured Put score|Nota da venda de put com garantia
Screening window|Janela da triagem
Inside the screening window|Dentro da janela da triagem
Outside the screening window|Fora da janela da triagem
Within one week after the screening window|Até uma semana após a janela da triagem
Awaiting a technical grade, a stock price, and two weekly ranges|Aguardando nota técnica, preço da ação e duas faixas semanais
No upcoming date available. This earns limited points|Sem data futura disponível. A pontuação é limitada
Higher bullish scores receive more points|Notas mais altas de tendência de alta recebem mais pontos
Neutral to moderately bullish scores receive the most points|Notas de neutras a moderadamente otimistas recebem mais pontos
A pullback near the lower third receives the most points|Um recuo perto do terço inferior recebe mais pontos
Prices near the upper end receive more points|Preços perto do topo da faixa recebem mais pontos
Stock-level screen. Contract pricing, implied volatility, liquidity, strike and expiration require an options-chain check|Triagem por ação. Preço do contrato, volatilidade implícita, liquidez, preço de exercício e vencimento devem ser conferidos na cadeia de opções
Data Updates|Atualizações de dados
ETF charts & price history|Gráficos e histórico de preços de ETFs
ETF holdings & allocations|Posições e alocações de ETFs
Futures price history|Histórico de preços de futuros
Stock charts & price history|Gráficos e histórico de preços de ações
Technical grades & trade signals|Notas técnicas e sinais de negociação
Currency quotes & charts|Cotações e gráficos de câmbio
Currency reference rates|Taxas de câmbio de referência
Company profiles & reported earnings growth|Perfis de empresas e crescimento de lucros divulgado
Dividends, distributions & yield inputs|Dividendos, distribuições e dados de rendimento
Latest monthly observation through|Última observação mensal até
All tracked sector stocks are included|Todas as ações monitoradas do setor são incluídas
Latest|Mais recente
Showing|Exibindo
Enable|Ativar
Disable|Desativar
Level|Nível
Nearby|Próximo
Tracked|Monitorado
Insufficient data|Dados insuficientes
No grade changes|Sem alterações de nota
grade changes|alterações de nota
grade change|alteração de nota
technical grade|nota técnica
Home|Início
price change|variação de preço
rank #|posição nº
model rank|posição no modelo
from #|da posição nº
broker recommendation|recomendação da corretora
CNN Business · About & Facts ↗|CNN Business · Perfil e dados ↗
held-out historical signals|sinais históricos na amostra de validação
stocks scored across all|ações com nota em todos os
stocks scored|ações com nota
across two reported weeks|nas duas semanas informadas
prior reported weeks. Wider swings reduce this score|semanas anteriores informadas. Oscilações maiores reduzem esta nota
Targets and ranking use|Os alvos e o ranking usam
Targets use|Os alvos usam
timeframes|prazos
has been confirmed|foi confirmada
per 1|por 1
Language|Idioma
Research coverage|Cobertura de pesquisa
unavailable|indisponível
Market Leaders averages a stock’s percentile standing among sector peers over 1, 3 and 6 months. Each period counts equally. Outperforming more peers over several periods raises the score|Líderes de mercado calcula a média da posição percentual de uma ação diante das empresas do mesmo setor em 1, 3 e 6 meses. Os períodos têm pesos iguais. Superar mais empresas em vários períodos aumenta a nota
Recession Resilience weights defense during stress (30%), smaller drawdowns (20%), recovery (15%), bear-market projections (15%), consistency (10%), current strength (5%) and profitability (5%). High risk and gaps in stress or recovery evidence reduce the score|Resiliência à recessão pondera defesa em crises (30%), quedas menores (20%), recuperação (15%), projeções em mercados de baixa (15%), consistência (10%), força atual (5%) e lucratividade (5%). Risco elevado e dados insuficientes sobre crises ou recuperação reduzem a nota
Profit Potential weights historical returns (25%), median projected return (20%), recent returns (15%), the 75th-percentile projected return (15%), fundamentals (10%), consistency (5%), relative strength (5%) and downside quality (5%). Excessive risk reduces the score|Potencial de lucro pondera retornos históricos (25%), retorno mediano projetado (20%), retornos recentes (15%), retorno projetado no percentil 75 (15%), fundamentos (10%), consistência (5%), força relativa (5%) e qualidade da proteção contra perdas (5%). Risco excessivo reduz a nota
Each badge shows the selected model’s score rank within the selected sector scope. Sorting, searching and opening the watchlist preserve that rank. Daily return sorts the dated MarketScope snapshot’s one-day total return, highest or lowest first. Target sorts use the dated snapshot price and analyst targets. The 10-year return sort uses the annualized return shown on the card. Dividend yield uses trailing 12-month cash distributions divided by the snapshot price. Dividend ex-date sorts use the next announced ex-date or the latest reported ex-date. Equal values are ordered by ticker. Missing values appear last|Cada selo mostra a posição da ação no modelo e nos setores selecionados. A posição é preservada ao ordenar, pesquisar ou abrir a lista. O retorno diário é o retorno total de um dia registrado no MarketScope e pode ser ordenado do maior para o menor ou vice-versa. A ordenação por alvo usa o preço de referência e as projeções dos analistas. O retorno em 10 anos usa o valor anualizado exibido no cartão. O rendimento de dividendos divide os proventos dos últimos 12 meses pelo preço de referência. A ordenação por data ex usa a próxima data anunciada ou a última informada. Empates são ordenados pelo código. Dados ausentes aparecem por último
ETF listings are quoted in U.S. dollars and grouped by fund category. The 10-year return sort uses the annualized return shown on the card. ETF prices, historical returns and available fund data are sourced from Yahoo Finance. Distribution yield uses the reported yield when available, with trailing distributions divided by snapshot price as a fallback. Missing values appear last|Os ETFs são cotados em dólares americanos e agrupados por categoria. A ordenação por retorno em 10 anos usa o valor anualizado exibido no cartão. Os preços, retornos históricos e dados disponíveis dos fundos vêm do Yahoo Finance. O rendimento usa o valor informado ou, na falta dele, as distribuições recentes divididas pelo preço de referência. Dados ausentes aparecem por último
Technical grade changes are summarized per 30-minute market window. Each confirmed entry sends a separate alert when the scan publishes. Turn off multiple signals to include each stock at most once per Eastern Time day|As alterações de nota técnica são resumidas em janelas de mercado de 30 minutos. Cada entrada confirmada gera um alerta separado na publicação da análise. Desative vários sinais para receber cada ação no máximo uma vez por dia no horário de Nova York
Select one or more. Grades use the average of the selected timeframes with enough history. Weekly and monthly grades use completed periods|Selecione um ou mais prazos. A nota é a média dos prazos selecionados com histórico suficiente. As notas semanais e mensais usam períodos concluídos
Selected timeframes count equally. Scores measure technical conditions on closed bars. Missing volume is scored as neutral|Os prazos selecionados têm o mesmo peso. As notas usam candles fechados. Volume indisponível conta como neutro
Scans scheduled 7 minutes after each 15-minute candle closes during market hours. Automatic runs can arrive late|As análises são agendadas para 7 minutos após o fechamento de cada candle de 15 min durante o pregão. Execuções automáticas podem atrasar
Delivery failures in the last 24 hours recorded by the current service instance|Falhas de entrega registradas pelo serviço atual nas últimas 24 horas
Recent scan results filtered by your current settings. The scanner retains about 24 hours of changes|As análises recentes usam os filtros atuais. O histórico de alterações cobre cerca de 24 horas
Quotes are checked about every two minutes while this tab is open and can be delayed. Published dates advance when a new dataset or scan is available. Times are Eastern|Com a aba aberta, as cotações são consultadas a cada dois minutos, aproximadamente, e podem estar atrasadas. As datas avançam quando novos dados ou análises são publicados. Horários de Nova York
closed at|fechou a
1W, 1D and 1H are Buy or better|As notas semanal, diária e horária estão na faixa de Compra ou superior
is Buy or better|está na faixa de Compra ou superior
are Buy or better|estão na faixa de Compra ou superior
Group trades by|Agrupar operações por
Report date|Data do relatório
Total modeled executions|Total de execuções simuladas
Opened|Abertas
Modeled order activity|Atividade de ordens simuladas
No modeled executions in this period|Nenhuma execução simulada neste período
No filled modeled orders for this strategy|Nenhuma ordem simulada executada para esta estratégia
New York time. Weeks start Monday. Open P/L uses the latest available mark, grouped by entry date. Realized P/L is grouped by exit date.|Horário de Nova York. As semanas começam na segunda-feira. O resultado em aberto usa o preço mais recente disponível, agrupado pela data de entrada. O resultado realizado é agrupado pela data de saída.
Appearance|Aparência
Light|Claro
Dark|Escuro
Line|Linha
Candlesticks|Velas
Chart style|Estilo do gráfico
Chart timeframe|Intervalo do gráfico
Loading chart|Carregando gráfico
Chart history unavailable for this timeframe|Histórico indisponível para este intervalo
Reset zoom|Redefinir zoom
Show signal chart|Mostrar gráfico de sinais
Hide signal chart|Ocultar gráfico de sinais
Peak return after entry|Maior retorno após a entrada
Peak return uses available highs after the modeled entry and continues after exit|O maior retorno usa as máximas disponíveis após a entrada simulada e continua sendo acompanhado após a saída
It is shown after estimated costs|O retorno é exibido após os custos estimados
`.trim().split('\n').map(line => line.split('|')));

// Translate full labels first. Longer fragments also cover labels with market data
// inserted between words, while ticker symbols and provider facts keep their values.
const rankfolioPhrases = [...rankfolioTranslations.keys()]
  .filter(key => key.includes(' '))
  .sort((a, b) => b.length - a.length);
const rankfolioPhrasePattern = new RegExp(
  '(?<![\\p{L}\\p{N}])(?:' + rankfolioPhrases.map(key => key.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|') +
  ')(?![\\p{L}\\p{N}])', 'gu'
);

function translateRankfolio(text, locale) {
  if (locale !== 'pt-BR' || !text.trim()) return text;
  const label = text.trim();
  const punctuation = /[.!?]$/.test(label) ? label.slice(-1) : '';
  const direct = rankfolioTranslations.get(label) ??
    (punctuation && rankfolioTranslations.get(label.slice(0, -1))
      ? rankfolioTranslations.get(label.slice(0, -1)) + punctuation : null);
  if (direct) return text.replace(label, direct);

  return text
    .replace(/^(Save|Remove) (\S+) (?:to|from)( ETF)? watchlist$/, (_, action, symbol, etf) =>
      action === 'Save'
        ? 'Salvar ' + symbol + (etf ? ' na lista de ETFs' : ' na lista de acompanhamento')
        : 'Remover ' + symbol + (etf ? ' da lista de ETFs' : ' da lista de acompanhamento'))
    .replace(/\b15M closed at (.*?) above (.*?) at /g, 'Candle de 15 min fechou a $1 acima de $2 às ')
    .replace(/\b(Open|Close|Show|Confirmed|Showing|Latest|Level|Tracked) (?=\S)/, word =>
      rankfolioTranslations.get(word.trim()) + ' ')
    .replace(/(?:Strong Buy|Strong Sell|Watch \/ Neutral|Buy|Sell)(?= \d+\/100| →| \d+ →)/g,
      grade => rankfolioTranslations.get(grade))
    .replace(/\bInvalidation (?=\$)/g, 'Invalidação ')
    .replace(/\bReview by ([A-Z][a-z]{2}) (\d{1,2})\b/g, (_, month, day) => 'Revisar até ' + day + ' de ' + ({Jan:'jan.',Feb:'fev.',Mar:'mar.',Apr:'abr.',May:'mai.',Jun:'jun.',Jul:'jul.',Aug:'ago.',Sep:'set.',Oct:'out.',Nov:'nov.',Dec:'dez.'}[month] || month))
    .replace(rankfolioPhrasePattern, phrase => rankfolioTranslations.get(phrase))
    .replace(/\bShowing (\d+) of (\d+) holdings\b/g, 'Exibindo $1 de $2 posições')
    .replace(/\bConfirmed (?=\d)/g, 'Confirmada em ')
    .replace(/\bLatest (BUY|SELL)\b/g, (_, side) =>
      side === 'BUY' ? 'Última compra' : 'Última venda')
    .replace(/\b(\d+) of (\d+) stocks\b/g, '$1 de $2 ações')
    .replace(/\b(\d+) timeframes\b/g, '$1 prazos');
}

const rankfolioLanguageCache = 'rankfolio-preferences-v1';
const rankfolioLanguagePath = '/_preferences/language';



