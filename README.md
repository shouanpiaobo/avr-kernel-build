# avr kernel build (GitHub Actions)

Builds the Lenovo Legion Y70 新一代 (avr / XT2611-1 / Qualcomm alor) mainline kernel
from the denialwm/linux-perpetua tree with our port patch.

- `avr-port.patch` — all changes vs. linux-perpetua perpetua/v7.3:
  - devices/avr/{device,kernel.config}, arch/arm64/configs/alor.config
  - arch/arm64/boot/dts/qcom/alor*.dts* (from Motorola kernel-devicetree
    tag MMI-W3WWL36.65-11-18, adapted), plus dts Makefile entry
  - drivers/clk/qcom/gcc-alor.c (vdd stripped), Kconfig/Makefile entry
  - drivers/pinctrl/qcom/pinctrl-alor.c, Kconfig/Makefile entry
  - include/dt-bindings + include/linux headers from Motorola kernel-msm
  - include/dt-bindings/clock/qcom,rpmh.h + soc/qcom,rpmh-rsc.h macro additions
- `.github/workflows/build.yml` — clones linux-perpetua, applies the patch,
  runs `devices/config avr` and `make Image modules`, uploads artifacts.

Trigger: Actions → build-avr-kernel → Run workflow.
