# iOS antigo no Windows (iPod touch 2G / iOS 3.1.3)

Scripts e anotações para compilar e rodar o emulador
[samhenrigold/qemu-ios](https://github.com/samhenrigold/qemu-ios) no Windows, via WSL (Ubuntu).
O fork emula um iPod touch de 2ª geração com iOS 3.1.3, a mesma época e interface do iPhone 3G/3GS.

O projeto original só distribui versão pronta para macOS. Aqui a ideia é compilar no Linux do Windows.

## Requisitos

- Windows 10/11 com WSL 2 e Ubuntu (`wsl --install`)
- Uns 10 GB livres

## Passos

1. Dependências: `wsl -d Ubuntu -- bash scripts/01-deps.sh`
2. Compilar o emulador: *(em andamento)*
3. Firmware: *(em andamento)*
4. Rodar: *(em andamento)*

## Firmware

Este repositório **não contém nenhum arquivo da Apple** (IPSW, bootrom, NOR, NAND).
Eles ficam na pasta `firmware/`, que o `.gitignore` exclui.

## Créditos

- [devos50/qemu-ios](https://github.com/devos50/qemu-ios): projeto original
- [samhenrigold/qemu-ios](https://github.com/samhenrigold/qemu-ios): fork com iOS 3.1.3
