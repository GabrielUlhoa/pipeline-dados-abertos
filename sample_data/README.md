# Amostra para testes e CI

Recorte de 4 municípios (Niterói, Joinville, Campina Grande e Rio Branco), de janeiro a agosto
de 2026, no mesmo formato dos arquivos da ANP. Gerado por `scripts/gerar_amostra.py`.

- **Reais:** preço, data, produto, bandeira e município.
- **Fictícios:** razão social, CNPJ e endereço. "FULANO" e "BELTRANO DE TAL" usam números
  de teste, e um posto usa o CNPJ alfanumérico de exemplo da Receita Federal.

Defeitos incluídos de propósito no arquivo de gasolina e etanol de agosto: 4 linhas vazias,
3 duplicatas idênticas e 1 registro para cada um destes casos: preço conflitante, vírgula
perdida, decimal com ponto, CNPJ inválido, produto desconhecido, unidade errada, data
inexistente, data fora do mês, UF inexistente e bandeira ausente.

Variações de formato: ZIP e CSV, Windows-1252 sem BOM (julho, gasolina e etanol), CNPJ só com
dígitos e unidade `m3` no semestral de automotivos. Um posto também troca de bandeira em agosto.

Fonte: ANP, Série Histórica de Preços de Combustíveis (dados abertos).
