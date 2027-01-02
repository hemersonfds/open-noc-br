# Teste de velocidade

O padrão é o Speedtest da Ookla. Ele tem servidores em muitas cidades, então costuma haver um a poucos milissegundos de você. É isso que torna o número comparável com o contratado.

## Ligar

O programa é proprietário, por isso não vem junto e o teste nasce **desligado** até você decidir.

1. Leia os [termos da Ookla](https://www.speedtest.net/about/eula). O próprio programa avisa, ao rodar, que ele e os resultados são **só para uso pessoal e não comercial**, e que a Ookla coleta dados como o endereço IP e pode repassá-los a provedores e reguladores.
2. Se aceitar, no `noc.yaml`, em `medicao`:

   ```yaml
     programa_velocidade: ookla
     aceito_os_termos_da_ookla: true
   ```

3. Aplique:

   ```
   docker compose run --rm preparar
   ```
   ```
   docker compose up -d --build
   ```

   Os dois são necessários. `docker compose restart` não instala o programa, e o teste não sai.

Na construção, o seu computador baixa o programa do site da Ookla e só o aceita se for exatamente o arquivo conferido por nós (versão 1.3.0, x86 e ARM de 64 bits). O primeiro teste sai cerca de um minuto e meio depois de o coletor subir.

A imagem `open-noc-br-coletor-ookla` fica no seu computador. **Não a publique:** ela contém o programa da Ookla.

## Em empresa: LibreSpeed

Para uso comercial a Ookla exige outro contrato, com ela. A saída livre é o LibreSpeed:

```yaml
  programa_velocidade: librespeed
```

O limite dele é onde ficam os servidores públicos: em dezembro de 2026 não havia nenhum na América do Sul. Do Brasil ele acaba escolhendo um nos Estados Unidos, a mais de 100 ms, e a essa distância um teste não enche um link rápido. O número serve para comparar um dia com o outro, não para cobrar a operadora.

Para ter medida de verdade com ele, ponha um servidor [LibreSpeed](https://github.com/librespeed/speedtest) seu perto de você, numa internet melhor que a do link medido, e nunca atrás do próprio link:

```yaml
  servidor_velocidade: https://velocidade.exemplo.com
```

## Quando o painel não dá nota

Se o servidor do teste responde em mais de 40 ms, com qualquer um dos programas, o painel mostra a velocidade mas não dá nota nem porcentagem do contratado.

## Quanto isso gasta

Cada teste usa o link inteiro por uns 20 a 30 segundos. Num link de 300 Mbps são perto de 1 GB por teste e mais de 700 GB por mês com um teste por hora. Em plano com franquia, aumente `velocidade_a_cada` (em minutos) ou desligue com `0`. Testar demais também faz o servidor recusar; o mínimo aceito é 15 minutos.

O computador tem limite: placa de 1 Gbps ou processador fraco não medem um link de 2 Gbps.
