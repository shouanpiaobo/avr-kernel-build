#!/usr/bin/env python3
"""Apply AVR (Lenovo Legion Y70 2026 / SM8845 alor) mainline bring-up fixes
on top of avr-port.patch inside the cloned linux-perpetua tree.

Stage 1: TLMM reserved ranges, ramoops, portrait 1440x3168 fbcon, relaxed
         fdt-handoff, mainline apps_rsc/rpmhcc, disable incompatible early nodes.
Stage 2: Mainline TCSR (kaanapali), APPS SMMU, 36-bit soc dma-ranges, 19.2 MHz
         bi_tcxo_div2 for GCC, GCC USB GDSCs, SPMI + PMIH010x eUSB2 repeater,
         USB HS gadget (SSH 10.77.71.2 + fastbootd), and UFS storage.
Stage 3: DRM SimpleDRM (/dev/dri/card0), PMK8850 (Power/Vol-Down/RTC/reboot-mode),
         PMH0101 (Vol-Up), and AI Assist key.
Stage 4: Hardware Adreno 829 GPU (Molokai SM8845 GPUCC, GXCLKCTL, RPMHPD, LLCC,
         Adreno SMMU, GMU with empty-GMxC fallback, a8xx catalog + UBWC + socinfo,
         msm.separate_gpu_kms=1) and OVERLAY_FS for boot_b stock-firmware tail.
Stage 5: Goodix GT9916 touchscreen on SPI4 (qupv3_1 + qupv3_se4_spi FIFO mode +
         PM8550 B_E0 RPMh LDO4 1.8V / LDO14 3.2V), fix PMIC SID 1 (PM8550 12-GPIO
         for Volume Up), native BOE ILI97701A 120Hz DSC panel, and systemd.gpt_auto=0.
Stage 6: 5G SIM Mobile Data (mainline Modem MPSS PAS, IPA v5.5, RMTFS, IMEM SRAM,
         QRTR/GLINK, PD-Mapper alor match, dmail) + ADSP PAS + SOCCP PAS & PMIC
         GLINK battery/charging status.
"""
import base64
import zlib
from pathlib import Path

ROOT = Path(".")
DTS = ROOT / "arch/arm64/boot/dts/qcom/alor-avr-base.dts"
DTSI = ROOT / "arch/arm64/boot/dts/qcom/alor.dtsi"
GCC_C = ROOT / "drivers/clk/qcom/gcc-alor.c"
GPUCC_C = ROOT / "drivers/clk/qcom/gpucc-kaanapali.c"
ADRENO_H = ROOT / "drivers/gpu/drm/msm/adreno/adreno_gpu.h"
GMU_C = ROOT / "drivers/gpu/drm/msm/adreno/a6xx_gmu.c"
CAT_C = ROOT / "drivers/gpu/drm/msm/adreno/a6xx_catalog.c"
UBWC_C = ROOT / "drivers/soc/qcom/ubwc_config.c"
IDS_H = ROOT / "include/dt-bindings/arm/qcom,ids.h"
SOCINFO_C = ROOT / "drivers/soc/qcom/socinfo.c"
PD_MAPPER_C = ROOT / "drivers/soc/qcom/qcom_pd_mapper.c"
RPMHPD_C = ROOT / "drivers/pmdomain/qcom/rpmhpd.c"
Q6V5_PAS_C = ROOT / "drivers/remoteproc/qcom_q6v5_pas.c"
PINCTRL_C = ROOT / "drivers/pinctrl/qcom/pinctrl-alor.c"
GOODIX_C = ROOT / "drivers/input/touchscreen/goodix_berlin_core.c"
TS_DIR = ROOT / "drivers/input/touchscreen"
TS_KCONFIG = TS_DIR / "Kconfig"
TS_MAKEFILE = TS_DIR / "Makefile"
GOODIX_THP_DIR = TS_DIR / "goodix_thp"
PANEL_DIR = ROOT / "drivers/gpu/drm/panel"
PANEL_BOE_C = PANEL_DIR / "panel-boe-ili97701a.c"
PANEL_KCONFIG = PANEL_DIR / "Kconfig"
PANEL_MAKEFILE = PANEL_DIR / "Makefile"
CFG = ROOT / "arch/arm64/configs/alor.config"
DEV_CFG = ROOT / "devices/avr/kernel.config"
MOLOKAI_ICC_C = ROOT / "drivers/interconnect/qcom/molokai.c"
MOLOKAI_ICC_H = ROOT / "include/dt-bindings/interconnect/qcom,molokai-rpmh.h"
ICC_KCONFIG = ROOT / "drivers/interconnect/qcom/Kconfig"
ICC_MAKEFILE = ROOT / "drivers/interconnect/qcom/Makefile"
BATTMGR_C = ROOT / "drivers/power/supply/qcom_battmgr.c"
POWER_KCONFIG = ROOT / "drivers/power/supply/Kconfig"


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    text = path.read_text(encoding="utf-8")
    count = text.count(old)
    assert count == 1, f"{path}: expected 1 match for {label}, found {count}"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"[fix_avr] applied: {label}")


# 1a. Add input/regulator headers to alor-avr-base.dts
OLD_INC = """#include "alor-moto-common-base.dtsi" """.rstrip()

NEW_INC = """#include "alor-moto-common-base.dtsi"
#include <dt-bindings/input/linux-event-codes.h>
#include <dt-bindings/regulator/qcom,rpmh-regulator.h>
#include <dt-bindings/thermal/thermal.h>"""

replace_once(DTS, OLD_INC, NEW_INC, "alor-avr-base.dts input/regulator headers")

# 1a2. Drop downstream modem_pas memory-region override (&system_cma) in alor-avr-base.dts
OLD_MODEM_OVR = """\tmodem_pas: remoteproc-mss@04080000 {
\t\tmemory-region = <&mpss_mem &q6_mpss_dtb_mem &system_cma &dsm_partition_1_mem>;
\t};"""

NEW_MODEM_OVR = """\t/* modem_pas mainline memory-region is configured in alor.dtsi */"""

replace_once(DTS, OLD_MODEM_OVR, NEW_MODEM_OVR, "alor-avr-base.dts drop stale modem_pas memory-region override")

# 1b. Fix alor-avr-base.dts (Stage 1 + Stage 2 + Stage 3)
OLD_BASE = """/* Perpetua: replace the bootloader's vendor tree (base "alor SoC" + dtbo "avr") */
/ {
\treserved-memory {
\t\tcont_splash_mem: cont-splash@fc800000 {
\t\t\treg = <0x0 0xfc800000 0x0 0x2b00000>;
\t\t\tno-map;
\t\t};
\t};

\tchosen {
\t\t#address-cells = <2>;
\t\t#size-cells = <2>;
\t\tranges;

\t\tfdt-handoff {
\t\t\tstock-compatible = "qcom,alor-qrd", "qcom,alor", "qcom,qrd";
\t\t\tstock-model = "avr", "Qualcomm Technologies, Inc. Alor SoC";
\t\t\tkeep-initrd;
\t\t};

\t\t/* Bring-up console: ABL's splash framebuffer, 3168x1440 */
\t\tframebuffer: framebuffer@fc800000 {
\t\t\tcompatible = "simple-framebuffer";
\t\t\treg = <0x0 0xfc800000 0x0 (3168 * 1440 * 4)>;
\t\t\twidth = <3168>;
\t\t\theight = <1440>;
\t\t\tstride = <(3168 * 4)>;
\t\t\tformat = "a8r8g8b8";
\t\t};
\t};
};"""

NEW_BASE = """/* Protect TrustZone-locked GPIOs so pinctrl-alor does not trigger an XPU crash */
&tlmm {
\tgpio-reserved-ranges = <36 8>, <46 1>, <56 4>, <72 4>, <148 2>;

\tkey_ai_default: key-ai-default-state {
\t\tpins = "gpio124";
\t\tfunction = "gpio";
\t\tbias-pull-up;
\t\tinput-enable;
\t};

\tqup_spi4_data_clk: qup-spi4-data-clk-state {
\t\tmiso-pins {
\t\t\tpins = "gpio48";
\t\t\tfunction = "qup1_se4_l0";
\t\t\tdrive-strength = <6>;
\t\t\tbias-disable;
\t\t};

\t\tmosi-pins {
\t\t\tpins = "gpio49";
\t\t\tfunction = "qup1_se4_l1";
\t\t\tdrive-strength = <6>;
\t\t\tbias-disable;
\t\t};

\t\tclk-pins {
\t\t\tpins = "gpio50";
\t\t\tfunction = "qup1_se4_l2";
\t\t\tdrive-strength = <6>;
\t\t\tbias-disable;
\t\t};
\t};

\tqup_spi4_cs: qup-spi4-cs-state {
\t\tpins = "gpio51";
\t\tfunction = "qup1_se4_l3";
\t\tdrive-strength = <6>;
\t\tbias-disable;
\t};

\tts_int_active: ts-int-active-state {
\t\tpins = "gpio55";
\t\tfunction = "gpio";
\t\tdrive-strength = <8>;
\t\tbias-pull-up;
\t};

\tts_rst_active: ts-rst-active-state {
\t\tpins = "gpio161";
\t\tfunction = "gpio";
\t\tdrive-strength = <8>;
\t\tbias-disable;
\t};

\tsde_dsi_active: sde-dsi-active-state {
\t\tpins = "gpio146";
\t\tfunction = "gpio";
\t\tdrive-strength = <8>;
\t\tbias-disable;
\t};

\tsde_dsi_suspend: sde-dsi-suspend-state {
\t\tpins = "gpio146";
\t\tfunction = "gpio";
\t\tdrive-strength = <2>;
\t\tbias-pull-down;
\t};

\tsde_te_active: sde-te-active-state {
\t\tpins = "gpio86";
\t\tfunction = "mdp_vsync";
\t\tdrive-strength = <2>;
\t\tbias-pull-down;
\t};

\tfps_rst_active: fps-rst-active-state {
\t\tpins = "gpio21";
\t\tfunction = "gpio";
\t\tdrive-strength = <2>;
\t\tbias-disable;
\t};

\tfps_int_active: fps-int-active-state {
\t\tpins = "gpio147";
\t\tfunction = "gpio";
\t\tdrive-strength = <2>;
\t\tbias-pull-down;
\t\tinput-enable;
\t};
};

/* Unblock fw_devlink on gcc-alor and feed 19.2 MHz bi_tcxo_div2 (matching kaanapali) */
&gcc {
\t/delete-property/ vdd_cx-supply;
\t/delete-property/ vdd_mx-supply;
\tclocks = <&bi_tcxo_div2>,
\t\t <&pcie_0_pipe_clk>,
\t\t <&sleep_clk>,
\t\t <&ufs_phy_rx_symbol_0_clk>,
\t\t <&ufs_phy_rx_symbol_1_clk>,
\t\t <&ufs_phy_tx_symbol_0_clk>,
\t\t <&usb3_phy_wrapper_gcc_usb30_pipe_clk>;
};

/* Switch APPS SMMU to mainline qcom,smmu-500 (preserves bootloader display SMRs) */
&apps_smmu {
\tcompatible = "qcom,kaanapali-smmu-500", "qcom,smmu-500", "arm,mmu-500";
};

/* Switch GPUCC to mainline Molokai (SM8845) driver with 19.2 MHz bi_tcxo_div2 */
&gpucc {
\tcompatible = "qcom,molokai-gpucc";
\t/delete-property/ vdd_cx-supply;
\t/delete-property/ vdd_mx-supply;
\t/delete-property/ clock-names;
\tclocks = <&bi_tcxo_div2>,
\t\t <&gcc GCC_GPU_GPLL0_CLK_SRC>,
\t\t <&gcc GCC_GPU_GPLL0_DIV_CLK_SRC>;
};

/* Switch GPU SMMU (kgsl-smmu@3da0000) to mainline qcom,adreno-smmu */
&kgsl_smmu {
\tcompatible = "qcom,kaanapali-smmu-500",
\t\t     "qcom,adreno-smmu",
\t\t     "qcom,smmu-500",
\t\t     "arm,mmu-500";
\t/delete-property/ qcom,use-3-lvl-tables;
\t/delete-property/ qcom,actlr;
\t/delete-property/ interconnects;
\tclock-names = "hlos";
\tpower-domains = <&gpucc GPU_CC_CX_GDSC>;
};

/* Disable downstream kgsl stub so mainline gpu@3d00000 owns 0x3d00000 */
&msm_gpu {
\tstatus = "disabled";
};

/* Switch SPMI PMIC arbiter to mainline driver and expose PMK8550 (SID 0), PM8550 (SID 1), PMIH010x (SID 7) */
&pmic_arbiter {
\tcompatible = "qcom,kaanapali-spmi-pmic-arb", "qcom,glymur-spmi-pmic-arb";
};

&spmi0_bus {
\tpmk8550: pmic@0 {
\t\tcompatible = "qcom,pmk8550", "qcom,spmi-pmic";
\t\treg = <0x0 SPMI_USID>;
\t\t#address-cells = <1>;
\t\t#size-cells = <0>;

\t\tpmk8550_pon: pon@1300 {
\t\t\tcompatible = "qcom,pmk8350-pon";
\t\t\treg = <0x1300>, <0x800>;
\t\t\treg-names = "hlos", "pbs";

\t\t\tpon_pwrkey: pwrkey {
\t\t\t\tcompatible = "qcom,pmk8350-pwrkey";
\t\t\t\tinterrupts = <0x0 0x13 0x7 IRQ_TYPE_EDGE_BOTH>;
\t\t\t\tlinux,code = <KEY_POWER>;
\t\t\t};

\t\t\tpon_resin: resin {
\t\t\t\tcompatible = "qcom,pmk8350-resin";
\t\t\t\tinterrupts = <0x0 0x13 0x6 IRQ_TYPE_EDGE_BOTH>;
\t\t\t\tlinux,code = <KEY_VOLUMEDOWN>;
\t\t\t};
\t\t};

\t\tpmk8550_rtc: rtc@6100 {
\t\t\tcompatible = "qcom,pmk8350-rtc";
\t\t\treg = <0x6100>, <0x6200>;
\t\t\treg-names = "rtc", "alarm";
\t\t\tinterrupts = <0x0 0x62 0x1 IRQ_TYPE_EDGE_RISING>;
\t\t};

\t\tpmk8550_sdam_2: nvram@7100 {
\t\t\tcompatible = "qcom,spmi-sdam";
\t\t\treg = <0x7100>;
\t\t\t#address-cells = <1>;
\t\t\t#size-cells = <1>;
\t\t\tranges = <0 0x7100 0x100>;

\t\t\treboot_reason: reboot-reason@48 {
\t\t\t\treg = <0x48 0x1>;
\t\t\t\tbits = <1 7>;
\t\t\t};
\t\t};
\t};

\tpm8550: pmic@1 {
\t\tcompatible = "qcom,pm8550", "qcom,spmi-pmic";
\t\treg = <0x1 SPMI_USID>;
\t\t#address-cells = <1>;
\t\t#size-cells = <0>;

\t\tpm8550_gpios: gpio@8800 {
\t\t\tcompatible = "qcom,pm8550-gpio", "qcom,spmi-gpio";
\t\t\treg = <0x8800>;
\t\t\tgpio-controller;
\t\t\tgpio-ranges = <&pm8550_gpios 0 0 12>;
\t\t\t#gpio-cells = <2>;
\t\t\tinterrupt-controller;
\t\t\t#interrupt-cells = <2>;

\t\t\tvol_up_n: vol-up-n-state {
\t\t\t\tpins = "gpio6";
\t\t\t\tfunction = "normal";
\t\t\t\tinput-enable;
\t\t\t\tbias-pull-up;
\t\t\t\tpower-source = <1>;
\t\t\t};
\t\t};
\t};

\tpmih010x_pmic: pmic@7 {
\t\tcompatible = "qcom,pmih0108", "qcom,spmi-pmic";
\t\treg = <0x7 SPMI_USID>;
\t\t#address-cells = <1>;
\t\t#size-cells = <0>;

\t\tpmih010x_eusb2_rptr: phy@fd00 {
\t\t\tcompatible = "qcom,pm8550b-eusb2-repeater";
\t\t\treg = <0xfd00>;
\t\t\tvdd18-supply = <&vreg_usb_vdd18>;
\t\t\tvdd3-supply = <&vreg_usb_vdd3>;
\t\t\t#phy-cells = <0>;
\t\t};
\t};
};

/* Stage 5: RPMh VRM regulators for Goodix GT9916 touch + BOE ILI97701A DSI1 display */
&apps_rsc {
\tregulators-0 {
\t\tcompatible = "qcom,pm8550-rpmh-regulators";
\t\tqcom,pmic-id = "B_E0";

\t\tvreg_l4b_1p8: ldo4 {
\t\t\tregulator-name = "vreg_l4b_1p8";
\t\t\tregulator-min-microvolt = <1800000>;
\t\t\tregulator-max-microvolt = <1800000>;
\t\t\tregulator-initial-mode = <RPMH_REGULATOR_MODE_HPM>;
\t\t};

\t\tvreg_l9b_3p3: ldo9 {
\t\t\tregulator-name = "vreg_l9b_3p3";
\t\t\tregulator-min-microvolt = <3304000>;
\t\t\tregulator-max-microvolt = <3304000>;
\t\t\tregulator-initial-mode = <RPMH_REGULATOR_MODE_HPM>;
\t\t};

\t\tvreg_l10b_1p8: ldo10 {
\t\t\tregulator-name = "vreg_l10b_1p8";
\t\t\tregulator-min-microvolt = <1800000>;
\t\t\tregulator-max-microvolt = <1856000>;
\t\t\tregulator-initial-mode = <RPMH_REGULATOR_MODE_HPM>;
\t\t};

\t\tvreg_l11b_1p06: ldo11 {
\t\t\tregulator-name = "vreg_l11b_1p06";
\t\t\tregulator-min-microvolt = <1056000>;
\t\t\tregulator-max-microvolt = <1064000>;
\t\t\tregulator-initial-mode = <RPMH_REGULATOR_MODE_HPM>;
\t\t};

\t\tvreg_l13b_3p0: ldo13 {
\t\t\tregulator-name = "vreg_l13b_3p0";
\t\t\tregulator-min-microvolt = <3000000>;
\t\t\tregulator-max-microvolt = <3000000>;
\t\t\tregulator-initial-mode = <RPMH_REGULATOR_MODE_HPM>;
\t\t};

\t\tvreg_l14b_3p2: ldo14 {
\t\t\tregulator-name = "vreg_l14b_3p2";
\t\t\tregulator-min-microvolt = <3200000>;
\t\t\tregulator-max-microvolt = <3200000>;
\t\t\tregulator-initial-mode = <RPMH_REGULATOR_MODE_HPM>;
\t\t};
\t};

\tregulators-1 {
\t\tcompatible = "qcom,pm8550ve-rpmh-regulators";
\t\tqcom,pmic-id = "F_E0";

\t\tvreg_l2f_1p2: ldo2 {
\t\t\tregulator-name = "vreg_l2f_1p2";
\t\t\tregulator-min-microvolt = <1200000>;
\t\t\tregulator-max-microvolt = <1200000>;
\t\t\tregulator-initial-mode = <RPMH_REGULATOR_MODE_HPM>;
\t\t};
\t};

\tregulators-2 {
\t\tcompatible = "qcom,pm8550ve-rpmh-regulators";
\t\tqcom,pmic-id = "I_E0";

\t\tvreg_l2i_0p88: ldo2 {
\t\t\tregulator-name = "vreg_l2i_0p88";
\t\t\tregulator-min-microvolt = <880000>;
\t\t\tregulator-max-microvolt = <880000>;
\t\t\tregulator-initial-mode = <RPMH_REGULATOR_MODE_HPM>;
\t\t};
\t};
};

/* Stage 5: QUPv3 wrapper 1 + SPI4 (FIFO mode) + Goodix GT9916 touchscreen */
&gpi_dma1 {
\tstatus = "disabled";
};

&qupv3_1 {
\t/delete-property/ memory-region;
\t/delete-property/ qcom,iommu-geometry;
\t/delete-property/ qcom,iommu-dma;
\tranges = <0x0 0x0 0x0 0x10000000>;
\tstatus = "okay";
};

&qupv3_se4_spi {
\tcompatible = "qcom,geni-spi";
\t/delete-property/ reg-names;
\tclock-names = "se";
\t/delete-property/ interconnects;
\t/delete-property/ interconnect-names;
\t/delete-property/ dmas;
\t/delete-property/ dma-names;
\tpinctrl-names = "default";
\tpinctrl-0 = <&qup_spi4_data_clk>, <&qup_spi4_cs>;
\t/delete-property/ pinctrl-1;
\tstatus = "okay";

\ttouchscreen@0 {
\t\tcompatible = "goodix_thp";
\t\treg = <0>;
\t\tspi-max-frequency = <15000000>;
\t\tspi-mode = <0>;
\t\tbits-per-word = <8>;
\t\tchip-type = <2>;

\t\tinterrupts-extended = <&tlmm 55 IRQ_TYPE_EDGE_FALLING>;
\t\treset-gpios = <&tlmm 161 GPIO_ACTIVE_HIGH>;

\t\tgoodix,irq-flags = <0x2002>;
\t\tgoodix,panel-max-id = <10>;
\t\tgoodix,panel-max-x = <23040>;
\t\tgoodix,panel-max-y = <50688>;
\t\tgoodix,panel-max-w = <255>;
\t\tgoodix,panel-max-p = <4096>;
\t\tgoodix,iovdd-name = "iovdd";
\t\tiovdd-supply = <&vreg_l4b_1p8>;
\t\tgoodix,avdd-name = "avdd";
\t\tavdd-supply = <&vreg_l14b_3p2>;
\t\tgoodix,cpu-affinity = <0xf0>;
\t\tmmi,resolution_boost = <16>;

\t\tpanel = <&panel>;

\t\tpinctrl-names = "default";
\t\tpinctrl-0 = <&ts_int_active>, <&ts_rst_active>;
\t};
};

/* Disable downstream nodes replaced by mainline nodes or incompatible during bring-up */
&gic_its {
\tstatus = "disabled";
};

&memtimer {
\tstatus = "disabled";
};

&cpucp_scmi {
\tstatus = "disabled";
};

&pdp1 {
\tstatus = "disabled";
};

/* Mainline SCMI CPUFreq (Kaanapali-compatible PDP0 mailbox + perf protocol) */
&pdp0 {
\tcompatible = "qcom,kaanapali-cpucp-mbox", "qcom,x1e80100-cpucp-mbox";
\treg = <0x0 0x17610000 0x0 0x8000>, <0x0 0x19980000 0x0 0x8000>;
\t/delete-property/ reg-names;
\t/delete-property/ qcom,rx-chans;
};

&pdp_scmi_perf {
\t/delete-property/ #clock-cells;
\t#power-domain-cells = <1>;
};

&CPU0 {
\t/delete-property/ clocks;
\tpower-domains = <&CPU_PD0>, <&pdp_scmi_perf 0>;
\tpower-domain-names = "psci", "perf";
};

&CPU1 {
\t/delete-property/ clocks;
\tpower-domains = <&CPU_PD1>, <&pdp_scmi_perf 0>;
\tpower-domain-names = "psci", "perf";
};

&CPU2 {
\t/delete-property/ clocks;
\tpower-domains = <&CPU_PD2>, <&pdp_scmi_perf 0>;
\tpower-domain-names = "psci", "perf";
};

&CPU3 {
\t/delete-property/ clocks;
\tpower-domains = <&CPU_PD3>, <&pdp_scmi_perf 0>;
\tpower-domain-names = "psci", "perf";
};

&CPU4 {
\t/delete-property/ clocks;
\tpower-domains = <&CPU_PD4>, <&pdp_scmi_perf 0>;
\tpower-domain-names = "psci", "perf";
};

&CPU5 {
\t/delete-property/ clocks;
\tpower-domains = <&CPU_PD5>, <&pdp_scmi_perf 0>;
\tpower-domain-names = "psci", "perf";
};

&CPU6 {
\t/delete-property/ clocks;
\tpower-domains = <&CPU_PD6>, <&pdp_scmi_perf 1>;
\tpower-domain-names = "psci", "perf";
};

&CPU7 {
\t/delete-property/ clocks;
\tpower-domains = <&CPU_PD7>, <&pdp_scmi_perf 1>;
\tpower-domain-names = "psci", "perf";
};

&usb0 {
\tstatus = "disabled";
};

&eusb2_phy0 {
\tstatus = "disabled";
};

&usb_qmp_dp_phy {
\tstatus = "disabled";
};

&ufsphy_mem {
\tstatus = "disabled";
};

&ufshc_mem {
\tstatus = "disabled";
};

/* Perpetua: replace the bootloader's vendor tree (base "alor SoC" + dtbo "avr") */
/ {
\tmodel = "XT2611-1";

\treserved-memory {
\t\t/* Motorola stock ramoops region (from alor-moto-common-overlay.dtsi) */
\t\tramoops@ae000000 {
\t\t\tcompatible = "ramoops";
\t\t\treg = <0x0 0xae000000 0x0 0x60000>;
\t\t\tconsole-size = <0x40000>;
\t\t\trecord-size = <0x20000>;
\t\t\tno-map;
\t\t};

\t\tcont_splash_mem: cont-splash@fc800000 {
\t\t\treg = <0x0 0xfc800000 0x0 0x2b00000>;
\t\t\tno-map;
\t\t};

\t\t/* IPA DMA may only use IOVAs 0x20000000-0x3fffffff */
\t\tipa_iova_resv: ipa-iova-reserved {
\t\t\tiommu-addresses = <&ipa 0x0 0x0 0x0 0x20000000>,
\t\t\t\t\t  <&ipa 0x0 0x40000000 0xffffffff 0xc0000000>;
\t\t};

\t\trmtfs_mem: rmtfs@d7c00000 {
\t\t\tcompatible = "qcom,rmtfs-mem";
\t\t\treg = <0x0 0xd7c00000 0x0 0x400000>;
\t\t\tno-map;

\t\t\tqcom,client-id = <1>;
\t\t\tqcom,vmid = <QCOM_SCM_VMID_MSS_MSA>;
\t\t};
\t};

\tpmic_glink: pmic-glink {
\t\tcompatible = "qcom,kaanapali-pmic-glink", "qcom,pmic-glink";
\t\t#address-cells = <1>;
\t\t#size-cells = <0>;

\t\tconnector@0 {
\t\t\tcompatible = "usb-c-connector";
\t\t\treg = <0>;
\t\t\tpower-role = "dual";
\t\t\tdata-role = "dual";

\t\t\tports {
\t\t\t\t#address-cells = <1>;
\t\t\t\t#size-cells = <0>;

\t\t\t\tport@0 {
\t\t\t\t\treg = <0>;

\t\t\t\t\tpmic_glink_hs_in: endpoint {
\t\t\t\t\t\tremote-endpoint = <&usb_dwc3_hs>;
\t\t\t\t\t};
\t\t\t\t};
\t\t\t};
\t\t};
\t};

\tfingerprint {
\t\tcompatible = "goodix,g3s";
\t\tvdd-supply = <&vreg_l9b_3p3>;
\t\treset-gpios = <&tlmm 21 GPIO_ACTIVE_LOW>;
\t\tinterrupt-gpios = <&tlmm 147 GPIO_ACTIVE_HIGH>;
\t\tpinctrl-names = "default";
\t\tpinctrl-0 = <&fps_rst_active>, <&fps_int_active>;
\t};

\treboot-mode {
\t\tcompatible = "nvmem-reboot-mode";
\t\tnvmem-cells = <&reboot_reason>;
\t\tnvmem-cell-names = "reboot-mode";
\t\tmode-recovery = <0x01>;
\t\tmode-bootloader = <0x02>;
\t};

\tgpio-keys {
\t\tcompatible = "gpio-keys";
\t\tpinctrl-names = "default";
\t\tpinctrl-0 = <&vol_up_n>, <&key_ai_default>;

\t\tkey-volume-up {
\t\t\tlabel = "Volume Up";
\t\t\tlinux,code = <KEY_VOLUMEUP>;
\t\t\tgpios = <&pm8550_gpios 6 GPIO_ACTIVE_LOW>;
\t\t\tdebounce-interval = <15>;
\t\t\tlinux,can-disable;
\t\t\twakeup-source;
\t\t};

\t\tkey-ai-assist {
\t\t\tlabel = "AI Assist";
\t\t\tlinux,code = <KEY_SEARCH>;
\t\t\tgpios = <&tlmm 124 GPIO_ACTIVE_LOW>;
\t\t\tdebounce-interval = <15>;
\t\t\tlinux,can-disable;
\t\t\twakeup-source;
\t\t};
\t};

\t/* Bring-up fixed regulator placeholders (ABL leaves USB & UFS rails powered on) */
\tvreg_usb_vdd: regulator-usb-vdd {
\t\tcompatible = "regulator-fixed";
\t\tregulator-name = "vreg_usb_vdd";
\t\tregulator-min-microvolt = <880000>;
\t\tregulator-max-microvolt = <880000>;
\t\tregulator-always-on;
\t\tregulator-boot-on;
\t};

\tvreg_usb_vdda12: regulator-usb-vdda12 {
\t\tcompatible = "regulator-fixed";
\t\tregulator-name = "vreg_usb_vdda12";
\t\tregulator-min-microvolt = <1200000>;
\t\tregulator-max-microvolt = <1200000>;
\t\tregulator-always-on;
\t\tregulator-boot-on;
\t};

\tvreg_usb_vdd18: regulator-usb-vdd18 {
\t\tcompatible = "regulator-fixed";
\t\tregulator-name = "vreg_usb_vdd18";
\t\tregulator-min-microvolt = <1800000>;
\t\tregulator-max-microvolt = <1800000>;
\t\tregulator-always-on;
\t\tregulator-boot-on;
\t};

\tvreg_usb_vdd3: regulator-usb-vdd3 {
\t\tcompatible = "regulator-fixed";
\t\tregulator-name = "vreg_usb_vdd3";
\t\tregulator-min-microvolt = <3080000>;
\t\tregulator-max-microvolt = <3080000>;
\t\tregulator-always-on;
\t\tregulator-boot-on;
\t};

\tvreg_ufs_vcc: regulator-ufs-vcc {
\t\tcompatible = "regulator-fixed";
\t\tregulator-name = "vreg_ufs_vcc";
\t\tregulator-min-microvolt = <2500000>;
\t\tregulator-max-microvolt = <2500000>;
\t\tregulator-always-on;
\t\tregulator-boot-on;
\t};

\tvreg_ufs_vccq: regulator-ufs-vccq {
\t\tcompatible = "regulator-fixed";
\t\tregulator-name = "vreg_ufs_vccq";
\t\tregulator-min-microvolt = <1200000>;
\t\tregulator-max-microvolt = <1200000>;
\t\tregulator-always-on;
\t\tregulator-boot-on;
\t};

\tvreg_ufs_vdda_phy: regulator-ufs-vdda-phy {
\t\tcompatible = "regulator-fixed";
\t\tregulator-name = "vreg_ufs_vdda_phy";
\t\tregulator-min-microvolt = <912000>;
\t\tregulator-max-microvolt = <912000>;
\t\tregulator-always-on;
\t\tregulator-boot-on;
\t};

\tvreg_ufs_vdda_pll: regulator-ufs-vdda-pll {
\t\tcompatible = "regulator-fixed";
\t\tregulator-name = "vreg_ufs_vdda_pll";
\t\tregulator-min-microvolt = <1200000>;
\t\tregulator-max-microvolt = <1200000>;
\t\tregulator-always-on;
\t\tregulator-boot-on;
\t};

\tchosen {
\t\t#address-cells = <2>;
\t\t#size-cells = <2>;
\t\tranges;

\t\t/delete-property/ stdout-path;
\t\tbootargs = "rdinit=/init console=tty0 loglevel=7 ignore_loglevel fw_devlink=permissive clk_ignore_unused pd_ignore_unused cpuidle.off=1 fbcon=nodefer,font:TER16x32 systemd.gpt_auto=0 panic=20 bootconfig";

\t\tfdt-handoff {
\t\t\tstock-compatible = "qcom,avr", "motorola,avr",
\t\t\t\t\t   "qcom,alor-qrd", "qcom,alor-mtp",
\t\t\t\t\t   "qcom,alor-atp", "qcom,alor",
\t\t\t\t\t   "qcom,qrd";
\t\t\tkeep-initrd;
\t\t\tkeep-bootargs = "androidboot.slot_suffix=";
\t\t};

\t\t/* SimpleDRM / simple-framebuffer on ABL's splash framebuffer, portrait 1440x3168 */
\t\tframebuffer: framebuffer@fc800000 {
\t\t\tcompatible = "simple-framebuffer";
\t\t\treg = <0x0 0xfc800000 0x0 (1440 * 3168 * 4)>;
\t\t\twidth = <1440>;
\t\t\theight = <3168>;
\t\t\tstride = <(1440 * 4)>;
\t\t\tformat = "a8r8g8b8";
\t\t\tmemory-region = <&cont_splash_mem>;
\t\t\tclocks = <&gcc GCC_DISP_HF_AXI_CLK>,
\t\t\t\t <&dispcc DISP_CC_MDSS_AHB_CLK>,
\t\t\t\t <&dispcc DISP_CC_MDSS_MDP_CLK>,
\t\t\t\t <&dispcc DISP_CC_MDSS_VSYNC_CLK>,
\t\t\t\t <&dispcc DISP_CC_MDSS_ESC1_CLK>,
\t\t\t\t <&dispcc DISP_CC_MDSS_BYTE1_CLK>,
\t\t\t\t <&dispcc DISP_CC_MDSS_BYTE1_INTF_CLK>,
\t\t\t\t <&dispcc DISP_CC_MDSS_PCLK1_CLK>;
\t\t\tpower-domains = <&dispcc DISP_CC_MDSS_CORE_GDSC>,
\t\t\t\t\t<&dispcc DISP_CC_MDSS_CORE_INT2_GDSC>;
\t\t};
\t};

\t/* 19.2 MHz bi_tcxo for GCC (RPMH_CXO_CLK is 38.4 MHz = xo_board / 2) */
\tbi_tcxo_div2: bi-tcxo-div2-clk {
\t\tcompatible = "fixed-factor-clock";
\t\t#clock-cells = <0>;
\t\tclocks = <&rpmhcc RPMH_CXO_CLK>;
\t\tclock-mult = <1>;
\t\tclock-div = <2>;
\t};
};

&soc {
\t/* Match anoc_1_qtb 36-bit IOVA limit so SMMU does not hand 40-bit IOVAs to UFS/USB */
\tdma-ranges = <0x0 0x0 0x0 0x0 0x10 0x0>;

\t/* Mainline USB2 eUSB2 PHY + DWC3 peripheral gadget (SSH 10.77.71.2 + fastbootd) */
\tusb_hsphy: phy@88e3000 {
\t\tcompatible = "qcom,kaanapali-m31-eusb2-phy",
\t\t\t     "qcom,sm8750-m31-eusb2-phy";
\t\treg = <0x0 0x088e3000 0x0 0x29c>;
\t\tclocks = <&tcsrcc TCSR_USB2_CLKREF_EN>;
\t\tclock-names = "ref";
\t\tresets = <&gcc GCC_QUSB2PHY_PRIM_BCR>;
\t\tvdd-supply = <&vreg_usb_vdd>;
\t\tvdda12-supply = <&vreg_usb_vdda12>;
\t\tphys = <&pmih010x_eusb2_rptr>;
\t\t#phy-cells = <0>;
\t\tstatus = "okay";
\t};

\tusb_mainline: usb@a600000 {
\t\tcompatible = "qcom,kaanapali-dwc3", "qcom,snps-dwc3";
\t\treg = <0x0 0x0a600000 0x0 0xfc100>;

\t\tclocks = <&gcc GCC_CFG_NOC_USB3_PRIM_AXI_CLK>,
\t\t\t <&gcc GCC_USB30_PRIM_MASTER_CLK>,
\t\t\t <&gcc GCC_AGGRE_USB3_PRIM_AXI_CLK>,
\t\t\t <&gcc GCC_USB30_PRIM_SLEEP_CLK>,
\t\t\t <&gcc GCC_USB30_PRIM_MOCK_UTMI_CLK>;
\t\tclock-names = "cfg_noc", "core", "iface", "sleep", "mock_utmi";

\t\tassigned-clocks = <&gcc GCC_USB30_PRIM_MOCK_UTMI_CLK>,
\t\t\t\t  <&gcc GCC_USB30_PRIM_MASTER_CLK>;
\t\tassigned-clock-rates = <19200000>, <200000000>;

\t\tinterrupts-extended = <&intc GIC_SPI 133 IRQ_TYPE_LEVEL_HIGH>,
\t\t\t\t      <&intc GIC_SPI 130 IRQ_TYPE_LEVEL_HIGH>,
\t\t\t\t      <&intc GIC_SPI 131 IRQ_TYPE_LEVEL_HIGH>,
\t\t\t\t      <&pdc 14 IRQ_TYPE_EDGE_BOTH>,
\t\t\t\t      <&pdc 15 IRQ_TYPE_EDGE_BOTH>,
\t\t\t\t      <&pdc 17 IRQ_TYPE_LEVEL_HIGH>;
\t\tinterrupt-names = "dwc_usb3", "pwr_event", "hs_phy_irq",
\t\t\t\t  "dp_hs_phy_irq", "dm_hs_phy_irq", "ss_phy_irq";

\t\tpower-domains = <&gcc GCC_USB30_PRIM_GDSC>;
\t\tresets = <&gcc GCC_USB30_PRIM_BCR>;
\t\tiommus = <&apps_smmu 0x40 0x0>;

\t\tphys = <&usb_hsphy>;
\t\tphy-names = "usb2-phy";

\t\tqcom,select-utmi-as-pipe-clk;
\t\tdr_mode = "otg";
\t\tusb-role-switch;
\t\trole-switch-default-mode = "peripheral";
\t\tmaximum-speed = "high-speed";

\t\tsnps,hird-threshold = /bits/ 8 <0x0>;
\t\tsnps,usb2-gadget-lpm-disable;
\t\tsnps,dis_u2_susphy_quirk;
\t\tsnps,dis_enblslpm_quirk;
\t\tsnps,dis-u1-entry-quirk;
\t\tsnps,dis-u2-entry-quirk;
\t\tsnps,is-utmi-l1-suspend;
\t\tsnps,usb2-lpm-disable;
\t\tsnps,has-lpm-erratum;
\t\ttx-fifo-resize;
\t\tdma-coherent;
\t\tstatus = "okay";

\t\tports {
\t\t\t#address-cells = <1>;
\t\t\t#size-cells = <0>;

\t\t\tport@0 {
\t\t\t\treg = <0>;

\t\t\t\tusb_dwc3_hs: endpoint {
\t\t\t\t\tremote-endpoint = <&pmic_glink_hs_in>;
\t\t\t\t};
\t\t\t};
\t\t};
\t};

\t/* Mainline UFS PHY + Host Controller */
\tufs_mem_phy: phy@1d80000 {
\t\tcompatible = "qcom,kaanapali-qmp-ufs-phy", "qcom,sm8750-qmp-ufs-phy";
\t\treg = <0x0 0x01d80000 0x0 0x2000>;

\t\tclocks = <&rpmhcc RPMH_CXO_CLK>,
\t\t\t <&gcc GCC_UFS_PHY_PHY_AUX_CLK>,
\t\t\t <&tcsrcc TCSR_UFS_CLKREF_EN>;
\t\tclock-names = "ref", "ref_aux", "qref";

\t\tresets = <&ufs_mem_hc 0>;
\t\treset-names = "ufsphy";
\t\tpower-domains = <&gcc GCC_UFS_MEM_PHY_GDSC>;

\t\tvdda-phy-supply = <&vreg_ufs_vdda_phy>;
\t\tvdda-pll-supply = <&vreg_ufs_vdda_pll>;

\t\t#clock-cells = <1>;
\t\t#phy-cells = <0>;
\t\tstatus = "okay";
\t};

\tufs_mem_hc: ufs@1d84000 {
\t\tcompatible = "qcom,kaanapali-ufshc", "qcom,ufshc", "jedec,ufs-2.0";
\t\treg = <0x0 0x01d84000 0x0 0x3000>;
\t\tinterrupts = <GIC_SPI 265 IRQ_TYPE_LEVEL_HIGH>;

\t\tclocks = <&gcc GCC_UFS_PHY_AXI_CLK>,
\t\t\t <&gcc GCC_AGGRE_UFS_PHY_AXI_CLK>,
\t\t\t <&gcc GCC_UFS_PHY_AHB_CLK>,
\t\t\t <&gcc GCC_UFS_PHY_UNIPRO_CORE_CLK>,
\t\t\t <&rpmhcc RPMH_LN_BB_CLK3>,
\t\t\t <&gcc GCC_UFS_PHY_TX_SYMBOL_0_CLK>,
\t\t\t <&gcc GCC_UFS_PHY_RX_SYMBOL_0_CLK>,
\t\t\t <&gcc GCC_UFS_PHY_RX_SYMBOL_1_CLK>;
\t\tclock-names = "core_clk",
\t\t\t      "bus_aggr_clk",
\t\t\t      "iface_clk",
\t\t\t      "core_clk_unipro",
\t\t\t      "ref_clk",
\t\t\t      "tx_lane0_sync_clk",
\t\t\t      "rx_lane0_sync_clk",
\t\t\t      "rx_lane1_sync_clk";

\t\toperating-points-v2 = <&ufs_mainline_opp_table>;

\t\tresets = <&gcc GCC_UFS_PHY_BCR>;
\t\treset-names = "rst";
\t\treset-gpios = <&tlmm 205 GPIO_ACTIVE_LOW>;
\t\tpower-domains = <&gcc GCC_UFS_PHY_GDSC>;

\t\tiommus = <&apps_smmu 0x60 0x0>;
\t\tdma-coherent;
\t\tlanes-per-direction = <2>;
\t\tphys = <&ufs_mem_phy>;
\t\tphy-names = "ufsphy";

\t\tvcc-supply = <&vreg_ufs_vcc>;
\t\tvccq-supply = <&vreg_ufs_vccq>;

\t\t#reset-cells = <1>;
\t\tstatus = "okay";

\t\tufs_mainline_opp_table: opp-table {
\t\t\tcompatible = "operating-points-v2";

\t\t\topp-100000000 {
\t\t\t\topp-hz = /bits/ 64 <100000000>,
\t\t\t\t\t /bits/ 64 <0>,
\t\t\t\t\t /bits/ 64 <0>,
\t\t\t\t\t /bits/ 64 <100000000>,
\t\t\t\t\t /bits/ 64 <0>,
\t\t\t\t\t /bits/ 64 <0>,
\t\t\t\t\t /bits/ 64 <0>,
\t\t\t\t\t /bits/ 64 <0>;
\t\t\t};

\t\t\topp-403000000 {
\t\t\t\topp-hz = /bits/ 64 <403000000>,
\t\t\t\t\t /bits/ 64 <0>,
\t\t\t\t\t /bits/ 64 <0>,
\t\t\t\t\t /bits/ 64 <403000000>,
\t\t\t\t\t /bits/ 64 <0>,
\t\t\t\t\t /bits/ 64 <0>,
\t\t\t\t\t /bits/ 64 <0>,
\t\t\t\t\t /bits/ 64 <0>;
\t\t\t};
\t\t};
\t};

\t/* Mainline Adreno 829 GPU + GMU (Molokai / SM8845) */
\tgpu: gpu@3d00000 {
\t\tcompatible = "qcom,adreno-44030a20", "qcom,adreno";
\t\treg = <0x0 0x03d00000 0x0 0x6c000>,
\t\t      <0x0 0x03d9e000 0x0 0x2000>;
\t\treg-names = "kgsl_3d0_reg_memory",
\t\t\t    "cx_mem";

\t\tinterrupts = <GIC_SPI 300 IRQ_TYPE_LEVEL_HIGH>;

\t\tiommus = <&kgsl_smmu 0 0x0>,
\t\t\t <&kgsl_smmu 1 0x0>;

\t\toperating-points-v2 = <&gpu_opp_table>;

\t\tqcom,gmu = <&gmu>;
\t\t#cooling-cells = <2>;

\t\tgpu_zap_shader: zap-shader {
\t\t\tmemory-region = <&gpu_microcode_mem>;
\t\t\tfirmware-name = "qcom/gen80900_zap.mbn";
\t\t};

\t\tgpu_opp_table: opp-table {
\t\t\tcompatible = "operating-points-v2-adreno",
\t\t\t\t     "operating-points-v2";

\t\t\topp-195000000 {
\t\t\t\topp-hz = /bits/ 64 <195000000>;
\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_LOW_SVS_D2>;
\t\t\t\tqcom,opp-acd-level = <0xc82f5ffd>;
\t\t\t};

\t\t\topp-301000000 {
\t\t\t\topp-hz = /bits/ 64 <301000000>;
\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_LOW_SVS_D1>;
\t\t\t\tqcom,opp-acd-level = <0xc82f5ffd>;
\t\t\t};

\t\t\topp-403000000 {
\t\t\t\topp-hz = /bits/ 64 <403000000>;
\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_LOW_SVS>;
\t\t\t\tqcom,opp-acd-level = <0xc8295ffd>;
\t\t\t};

\t\t\topp-496000000 {
\t\t\t\topp-hz = /bits/ 64 <496000000>;
\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_LOW_SVS_L1>;
\t\t\t\tqcom,opp-acd-level = <0xc8295ffd>;
\t\t\t};

\t\t\topp-589000000 {
\t\t\t\topp-hz = /bits/ 64 <589000000>;
\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_SVS>;
\t\t\t\tqcom,opp-acd-level = <0xc02b5ffd>;
\t\t\t};

\t\t\topp-660000000 {
\t\t\t\topp-hz = /bits/ 64 <660000000>;
\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_SVS_L0>;
\t\t\t\tqcom,opp-acd-level = <0x882f5ffd>;
\t\t\t};

\t\t\topp-714000000 {
\t\t\t\topp-hz = /bits/ 64 <714000000>;
\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_SVS_L1>;
\t\t\t\tqcom,opp-acd-level = <0x882f5ffd>;
\t\t\t};

\t\t\topp-732000000 {
\t\t\t\topp-hz = /bits/ 64 <732000000>;
\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_SVS_L2>;
\t\t\t\tqcom,opp-acd-level = <0x882e5ffd>;
\t\t\t};

\t\t\topp-795000000 {
\t\t\t\topp-hz = /bits/ 64 <795000000>;
\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_NOM>;
\t\t\t\tqcom,opp-acd-level = <0x882d5ffd>;
\t\t\t};

\t\t\topp-891000000 {
\t\t\t\topp-hz = /bits/ 64 <891000000>;
\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_NOM_L1>;
\t\t\t\tqcom,opp-acd-level = <0xa82b5ffd>;
\t\t\t};

\t\t\topp-975000000 {
\t\t\t\topp-hz = /bits/ 64 <975000000>;
\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_TURBO>;
\t\t\t\tqcom,opp-acd-level = <0x882b5ffd>;
\t\t\t};

\t\t\topp-1025000000 {
\t\t\t\topp-hz = /bits/ 64 <1025000000>;
\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_TURBO_L0>;
\t\t\t\tqcom,opp-acd-level = <0xa82a5ffd>;
\t\t\t};

\t\t\topp-1075000000 {
\t\t\t\topp-hz = /bits/ 64 <1075000000>;
\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_TURBO_L1>;
\t\t\t\tqcom,opp-acd-level = <0x882a5ffd>;
\t\t\t};

\t\t\topp-1150000000 {
\t\t\t\topp-hz = /bits/ 64 <1150000000>;
\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_TURBO_L2>;
\t\t\t\tqcom,opp-acd-level = <0xa8295ffd>;
\t\t\t};

\t\t\topp-1225000000 {
\t\t\t\topp-hz = /bits/ 64 <1225000000>;
\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_TURBO_L3>;
\t\t\t\tqcom,opp-acd-level = <0x88295ffd>;
\t\t\t};
\t\t};
\t};

\tgmu: gmu@3d37000 {
\t\tcompatible = "qcom,adreno-gmu-829.0", "qcom,adreno-gmu";
\t\treg = <0x0 0x03d37000 0x0 0x68000>;
\t\treg-names = "gmu";

\t\tinterrupts = <GIC_SPI 304 IRQ_TYPE_LEVEL_HIGH>,
\t\t\t     <GIC_SPI 305 IRQ_TYPE_LEVEL_HIGH>;
\t\tinterrupt-names = "hfi", "gmu";

\t\tclocks = <&gpucc GPU_CC_AHB_CLK>,
\t\t\t <&gpucc GPU_CC_CX_GMU_CLK>,
\t\t\t <&gpucc GPU_CC_CXO_CLK>,
\t\t\t <&gcc GCC_GPU_GEMNOC_GFX_CLK>,
\t\t\t <&gpucc GPU_CC_HUB_CX_INT_CLK>;
\t\tclock-names = "ahb",
\t\t\t      "gmu",
\t\t\t      "cxo",
\t\t\t      "memnoc",
\t\t\t      "hub";

\t\tpower-domains = <&gpucc GPU_CC_CX_GDSC>,
\t\t\t\t<&gxclkctl GX_CLKCTL_GX_GDSC>;
\t\tpower-domain-names = "cx",
\t\t\t\t     "gx";

\t\tiommus = <&kgsl_smmu 5 0x0>;

\t\tqcom,qmp = <&aoss_qmp>;

\t\toperating-points-v2 = <&gmu_opp_table>;

\t\tgmu_opp_table: opp-table {
\t\t\tcompatible = "operating-points-v2";

\t\t\topp-475000000 {
\t\t\t\topp-hz = /bits/ 64 <475000000>;
\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_LOW_SVS_D1>;
\t\t\t};

\t\t\topp-575000000 {
\t\t\t\topp-hz = /bits/ 64 <575000000>;
\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_LOW_SVS>;
\t\t\t};

\t\t\topp-700000000 {
\t\t\t\topp-hz = /bits/ 64 <700000000>;
\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_SVS>;
\t\t\t};

\t\t\topp-725000000 {
\t\t\t\topp-hz = /bits/ 64 <725000000>;
\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_SVS_L1>;
\t\t\t};

\t\t\topp-750000000 {
\t\t\t\topp-hz = /bits/ 64 <750000000>;
\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_NOM>;
\t\t\t};
\t\t};
\t};

\t/* Stage 5: Native Kaanapali/Molokai MDSS + DPU + DSI1 + BOE ILI97701A 1440x3168 DSC panel */
\tmdss: display-subsystem@9800000 {
\t\tcompatible = "qcom,kaanapali-mdss";
\t\treg = <0x0 0x09800000 0x0 0x1000>;
\t\treg-names = "mdss";

\t\tinterrupts = <GIC_SPI 83 IRQ_TYPE_LEVEL_HIGH>;

\t\tclocks = <&dispcc DISP_CC_MDSS_AHB_CLK>,
\t\t\t <&gcc GCC_DISP_HF_AXI_CLK>,
\t\t\t <&dispcc DISP_CC_MDSS_MDP_CLK>,
\t\t\t <&dispcc DISP_CC_MDSS_AHB_SWI_CLK>;
\t\tresets = <&dispcc DISP_CC_MDSS_CORE_BCR>;

\t\tpower-domains = <&dispcc DISP_CC_MDSS_CORE_GDSC>,
\t\t\t\t<&dispcc DISP_CC_MDSS_CORE_INT2_GDSC>;

\t\tiommus = <&apps_smmu 0x800 0x2>;

\t\tinterrupt-controller;
\t\t#interrupt-cells = <1>;

\t\t#address-cells = <2>;
\t\t#size-cells = <2>;
\t\tranges;

\t\tstatus = "okay";

\t\tmdss_mdp: display-controller@9801000 {
\t\t\tcompatible = "qcom,kaanapali-dpu";
\t\t\treg = <0x0 0x09801000 0x0 0x1c8000>,
\t\t\t      <0x0 0x09b16000 0x0 0x3000>;
\t\t\treg-names = "mdp",
\t\t\t\t    "vbif";

\t\t\tinterrupts-extended = <&mdss 0>;

\t\t\tclocks = <&gcc GCC_DISP_HF_AXI_CLK>,
\t\t\t\t <&dispcc DISP_CC_MDSS_AHB_CLK>,
\t\t\t\t <&dispcc DISP_CC_MDSS_MDP_LUT_CLK>,
\t\t\t\t <&dispcc DISP_CC_MDSS_MDP_CLK>,
\t\t\t\t <&dispcc DISP_CC_MDSS_VSYNC_CLK>;
\t\t\tclock-names = "nrt_bus",
\t\t\t\t      "iface",
\t\t\t\t      "lut",
\t\t\t\t      "core",
\t\t\t\t      "vsync";

\t\t\tassigned-clocks = <&dispcc DISP_CC_MDSS_VSYNC_CLK>;
\t\t\tassigned-clock-rates = <19200000>;

\t\t\toperating-points-v2 = <&mdp_opp_table>;

\t\t\tpower-domains = <&rpmhpd RPMHPD_MMCX>;

\t\t\tports {
\t\t\t\t#address-cells = <1>;
\t\t\t\t#size-cells = <0>;

\t\t\t\tport@1 {
\t\t\t\t\treg = <1>;

\t\t\t\t\tdpu_intf2_out: endpoint {
\t\t\t\t\t\tremote-endpoint = <&mdss_dsi1_in>;
\t\t\t\t\t};
\t\t\t\t};
\t\t\t};

\t\t\tmdp_opp_table: opp-table {
\t\t\t\tcompatible = "operating-points-v2";

\t\t\t\topp-156000000 {
\t\t\t\t\topp-hz = /bits/ 64 <156000000>;
\t\t\t\t\trequired-opps = <&rpmhpd_opp_low_svs_d1>;
\t\t\t\t};

\t\t\t\topp-207000000 {
\t\t\t\t\topp-hz = /bits/ 64 <207000000>;
\t\t\t\t\trequired-opps = <&rpmhpd_opp_low_svs>;
\t\t\t\t};

\t\t\t\topp-337000000 {
\t\t\t\t\topp-hz = /bits/ 64 <337000000>;
\t\t\t\t\trequired-opps = <&rpmhpd_opp_svs>;
\t\t\t\t};

\t\t\t\topp-417000000 {
\t\t\t\t\topp-hz = /bits/ 64 <417000000>;
\t\t\t\t\trequired-opps = <&rpmhpd_opp_svs_l1>;
\t\t\t\t};

\t\t\t\topp-532000000 {
\t\t\t\t\topp-hz = /bits/ 64 <532000000>;
\t\t\t\t\trequired-opps = <&rpmhpd_opp_nom>;
\t\t\t\t};
\t\t\t};
\t\t};

\t\tmdss_dsi1: dsi@9ac3000 {
\t\t\tcompatible = "qcom,kaanapali-dsi-ctrl", "qcom,mdss-dsi-ctrl";
\t\t\treg = <0x0 0x09ac3000 0x0 0x1000>;
\t\t\treg-names = "dsi_ctrl";

\t\t\tinterrupts-extended = <&mdss 5>;

\t\t\tclocks = <&dispcc DISP_CC_MDSS_BYTE1_CLK>,
\t\t\t\t <&dispcc DISP_CC_MDSS_BYTE1_INTF_CLK>,
\t\t\t\t <&dispcc DISP_CC_MDSS_PCLK1_CLK>,
\t\t\t\t <&dispcc DISP_CC_MDSS_ESC1_CLK>,
\t\t\t\t <&dispcc DISP_CC_MDSS_AHB_CLK>,
\t\t\t\t <&gcc GCC_DISP_HF_AXI_CLK>,
\t\t\t\t <&mdss_dsi1_phy DSI_PIXEL_PLL_CLK>,
\t\t\t\t <&mdss_dsi1_phy DSI_BYTE_PLL_CLK>,
\t\t\t\t <&dispcc DISP_CC_ESYNC1_CLK>,
\t\t\t\t <&dispcc DISP_CC_OSC_CLK>,
\t\t\t\t <&dispcc DISP_CC_MDSS_BYTE1_CLK_SRC>,
\t\t\t\t <&dispcc DISP_CC_MDSS_PCLK1_CLK_SRC>;
\t\t\tclock-names = "byte",
\t\t\t\t      "byte_intf",
\t\t\t\t      "pixel",
\t\t\t\t      "core",
\t\t\t\t      "iface",
\t\t\t\t      "bus",
\t\t\t\t      "dsi_pll_pixel",
\t\t\t\t      "dsi_pll_byte",
\t\t\t\t      "esync",
\t\t\t\t      "osc",
\t\t\t\t      "byte_src",
\t\t\t\t      "pixel_src";

\t\t\toperating-points-v2 = <&mdss_dsi_opp_table>;

\t\t\tpower-domains = <&rpmhpd RPMHPD_MMCX>;

\t\t\tphys = <&mdss_dsi1_phy>;
\t\t\tphy-names = "dsi";

\t\t\tvdda-supply = <&vreg_l2f_1p2>;

\t\t\t#address-cells = <1>;
\t\t\t#size-cells = <0>;

\t\t\tstatus = "okay";

\t\t\tpanel: panel@0 {
\t\t\t\tcompatible = "boe,ili97701a";
\t\t\t\treg = <0>;

\t\t\t\treset-gpios = <&tlmm 146 GPIO_ACTIVE_LOW>;

\t\t\t\tvddio-supply = <&vreg_l10b_1p8>;
\t\t\t\tvdd-supply = <&vreg_l11b_1p06>;
\t\t\t\tvci-supply = <&vreg_l13b_3p0>;

\t\t\t\tpinctrl-names = "default", "sleep";
\t\t\t\tpinctrl-0 = <&sde_dsi_active>, <&sde_te_active>;
\t\t\t\tpinctrl-1 = <&sde_dsi_suspend>;

\t\t\t\tport {
\t\t\t\t\tpanel0_in: endpoint {
\t\t\t\t\t\tremote-endpoint = <&mdss_dsi1_out>;
\t\t\t\t\t};
\t\t\t\t};
\t\t\t};

\t\t\tports {
\t\t\t\t#address-cells = <1>;
\t\t\t\t#size-cells = <0>;

\t\t\t\tport@0 {
\t\t\t\t\treg = <0>;

\t\t\t\t\tmdss_dsi1_in: endpoint {
\t\t\t\t\t\tremote-endpoint = <&dpu_intf2_out>;
\t\t\t\t\t};
\t\t\t\t};

\t\t\t\tport@1 {
\t\t\t\t\treg = <1>;

\t\t\t\t\tmdss_dsi1_out: endpoint {
\t\t\t\t\t\tremote-endpoint = <&panel0_in>;
\t\t\t\t\t\tdata-lanes = <0 1 2 3>;
\t\t\t\t\t};
\t\t\t\t};
\t\t\t};

\t\t\tmdss_dsi_opp_table: opp-table {
\t\t\t\tcompatible = "operating-points-v2";

\t\t\t\topp-187500000 {
\t\t\t\t\topp-hz = /bits/ 64 <187500000>;
\t\t\t\t\trequired-opps = <&rpmhpd_opp_low_svs_d1>;
\t\t\t\t};

\t\t\t\topp-250000000 {
\t\t\t\t\topp-hz = /bits/ 64 <250000000>;
\t\t\t\t\trequired-opps = <&rpmhpd_opp_low_svs>;
\t\t\t\t};

\t\t\t\topp-312500000 {
\t\t\t\t\topp-hz = /bits/ 64 <312500000>;
\t\t\t\t\trequired-opps = <&rpmhpd_opp_svs>;
\t\t\t\t};

\t\t\t\topp-358000000 {
\t\t\t\t\topp-hz = /bits/ 64 <358000000>;
\t\t\t\t\trequired-opps = <&rpmhpd_opp_svs_l1>;
\t\t\t\t};
\t\t\t};
\t\t};

\t\tmdss_dsi1_phy: phy@9ac4000 {
\t\t\tcompatible = "qcom,kaanapali-dsi-phy-3nm";
\t\t\treg = <0x0 0x09ac4000 0x0 0x1cc>,
\t\t\t      <0x0 0x09ac4200 0x0 0x280>,
\t\t\t      <0x0 0x09ac4500 0x0 0x400>;
\t\t\treg-names = "dsi_phy",
\t\t\t\t    "dsi_phy_lane",
\t\t\t\t    "dsi_pll";

\t\t\tclocks = <&dispcc DISP_CC_MDSS_AHB_CLK>,
\t\t\t\t <&rpmhcc RPMH_CXO_CLK>;
\t\t\tclock-names = "iface",
\t\t\t\t      "ref";

\t\t\tvdds-supply = <&vreg_l2i_0p88>;

\t\t\t#clock-cells = <1>;
\t\t\t#phy-cells = <0>;

\t\t\tstatus = "okay";
\t\t};
\t};
};

&dispcc {
\tclocks = <&bi_tcxo_div2>,
\t\t <&bi_tcxo_div2>,
\t\t <0>,
\t\t <&sleep_clk>,
\t\t <0>,
\t\t <0>,
\t\t <0>,
\t\t <0>,
\t\t <0>,
\t\t <0>,
\t\t <0>,
\t\t <0>,
\t\t <0>,
\t\t <0>,
\t\t <&mdss_dsi1_phy DSI_BYTE_PLL_CLK>,
\t\t <&mdss_dsi1_phy DSI_PIXEL_PLL_CLK>;
\t/delete-property/ clock-names;
};"""

_thermal_blocks = []
for _z in ([f"cpu-0-{i}-{j}" for i in range(6) for j in range(2)] +
           [f"cpu-1-{i}-{j}" for i in range(2) for j in range(2)]):
    _lbl = _z.replace("-", "_")
    _cdev = "&CPU0" if _z.startswith("cpu-0-") else "&CPU6"
    _thermal_blocks.append(f"""\t{_z} {{
\t\tpolling-delay-passive = <100>;
\t\tpolling-delay = <0>;
\t\ttrips {{
\t\t\t{_lbl}_avr_passive: avr-passive {{
\t\t\t\ttemperature = <90000>;
\t\t\t\thysteresis = <5000>;
\t\t\t\ttype = "passive";
\t\t\t}};
\t\t\tavr-crit {{
\t\t\t\ttemperature = <115000>;
\t\t\t\thysteresis = <0>;
\t\t\t\ttype = "critical";
\t\t\t}};
\t\t}};
\t\tcooling-maps {{
\t\t\tavr_cdev {{
\t\t\t\ttrip = <&{_lbl}_avr_passive>;
\t\t\t\tcooling-device = <{_cdev} THERMAL_NO_LIMIT THERMAL_NO_LIMIT>;
\t\t\t}};
\t\t}};
\t}};""")
for _idx in range(8):
    _thermal_blocks.append(f"""\tgpuss-{_idx} {{
\t\tpolling-delay-passive = <100>;
\t\tpolling-delay = <0>;
\t\ttrips {{
\t\t\ttj_cfg {{
\t\t\t\ttemperature = <92000>;
\t\t\t\thysteresis = <5000>;
\t\t\t}};
\t\t\tavr-crit {{
\t\t\t\ttemperature = <115000>;
\t\t\t\thysteresis = <0>;
\t\t\t\ttype = "critical";
\t\t\t}};
\t\t}};
\t\tcooling-maps {{
\t\t\tgpu{_idx}_cdev {{
\t\t\t\tcooling-device = <&gpu THERMAL_NO_LIMIT THERMAL_NO_LIMIT>;
\t\t\t}};
\t\t}};
\t}};""")
NEW_BASE += (
    "\n\n/* Mainline relaxed gaming thermal cooling (CPU 90C, GPU 92C, critical 115C) */\n"
    "&thermal_zones {\n" + "\n".join(_thermal_blocks) + "\n};"
)

replace_once(DTS, OLD_BASE, NEW_BASE, "alor-avr-base.dts Stage 1+2+3+4 fixes")

# 2. Fix GICv3 ITS address-cells mismatch in alor.dtsi
OLD_GIC = """\t\t#address-cells = <1>;
\t\t#size-cells = <1>;
\t\tgic_its: msi-controller@17040000 {
\t\tcompatible = "arm,gic-v3-its";
\t\t\tmsi-controller;
\t\t\t#msi-cells = <1>;
\t\t\treg = <0x17040000 0x20000>;
\t\t};"""

NEW_GIC = """\t\t#address-cells = <2>;
\t\t#size-cells = <2>;
\t\tgic_its: msi-controller@17040000 {
\t\t\tcompatible = "arm,gic-v3-its";
\t\t\tmsi-controller;
\t\t\t#msi-cells = <1>;
\t\t\treg = <0x0 0x17040000 0x0 0x40000>;
\t\t};"""

replace_once(DTSI, OLD_GIC, NEW_GIC, "alor.dtsi GICv3 ITS 2-cell reg")

# 3. Merge tcsr syscon into mainline tcsrcc (0x1fc0000 + 0x15044..0x1505c)
OLD_TCSR_SYSCON = """\ttcsr: syscon@1fc0000 {
\t\tcompatible = "syscon";
\t\treg = <0x0 0x1fc0000 0x0 0x30000>;
\t};"""

NEW_TCSR_SYSCON = """\t/* tcsr merged into tcsrcc: clock-controller@1fc0000 */"""

replace_once(DTSI, OLD_TCSR_SYSCON, NEW_TCSR_SYSCON, "alor.dtsi remove duplicate tcsr syscon")

OLD_TCSR = """\ttcsrcc: clock-controller@1fd5044 {
\t\tcompatible = "qcom,canoe-tcsrcc", "syscon";
\t\treg = <0x0 0x1fd5044 0x0 0x1c>;
\t\treg-name = "cc_base";
\t\t#clock-cells = <1>;
\t\t#reset-cells = <1>;
\t};"""

NEW_TCSR = """\ttcsr: tcsrcc: clock-controller@1fc0000 {
\t\tcompatible = "qcom,kaanapali-tcsr", "syscon";
\t\treg = <0x0 0x01fc0000 0x0 0x30000>;
\t\tclocks = <&rpmhcc RPMH_CXO_CLK>;
\t\t#clock-cells = <1>;
\t\t#reset-cells = <1>;
\t};"""

replace_once(DTSI, OLD_TCSR, NEW_TCSR, "alor.dtsi mainline kaanapali tcsrcc")

# 4. Convert apps_rsc and rpmhcc to mainline qcom,rpmh-rsc / qcom,kaanapali-rpmh-clk
OLD_RSC = """\tapps_rsc: rsc@18900000 {
\t\tlabel = "apps_rsc";
\t\tcompatible = "qcom,rpmh-rsc";
\t\treg = <0x0 0x18900000 0x0 0x10000>,
\t\t      <0x0 0x18910000 0x0 0x10000>,
\t\t      <0x0 0x18920000 0x0 0x10000>;
\t\treg-names = "drv-0", "drv-1", "drv-2";
\t\tqcom,drv-count = <3>;
\t\tinterrupts = <GIC_SPI 3 IRQ_TYPE_LEVEL_HIGH>,
\t\t\t     <GIC_SPI 4 IRQ_TYPE_LEVEL_HIGH>,
\t\t\t     <GIC_SPI 5 IRQ_TYPE_LEVEL_HIGH>;
\t\tpower-domains = <&CLUSTER_PD2>;

\t\tapps_rsc_drv2: drv@2 {
\t\t\tqcom,drv-id = <2>;
\t\t\tqcom,tcs-offset = <0xd00>;
\t\t\tqcom,tcs-distance = <0x2a0>;
\t\t\tchannel@0 {
\t\t\t\tqcom,tcs-config = <ACTIVE_TCS    3>,
\t\t\t\t\t\t  <SLEEP_TCS     2>,
\t\t\t\t\t\t  <WAKE_TCS      2>,
\t\t\t\t\t\t  <CONTROL_TCS   0>,
\t\t\t\t\t\t  <FAST_PATH_TCS 1>;
\t\t\t};

\t\t\tapps_bcm_voter: bcm_voter {
\t\t\t\tcompatible = "qcom,bcm-voter";
\t\t\t};

\t\t\trpmhcc: clock-controller {
\t\t\t\tcompatible = "qcom,alor-rpmh-clk";
\t\t\t\t#clock-cells = <1>;
\t\t\t};

\t\t\tdcvs_fp: qcom,dcvs-fp {
\t\t\t\tcompatible = "qcom,dcvs-fp";
\t\t\t\tqcom,ddr-bcm-name = "MC4";
\t\t\t\tqcom,llcc-bcm-name = "SH5";
\t\t\t};
\t\t};
\t};"""

NEW_RSC = """\tapps_rsc: apps_rsc_drv2: rsc@18900000 {
\t\tlabel = "apps_rsc";
\t\tcompatible = "qcom,rpmh-rsc";
\t\treg = <0x0 0x18900000 0x0 0x10000>,
\t\t      <0x0 0x18910000 0x0 0x10000>,
\t\t      <0x0 0x18920000 0x0 0x10000>;
\t\treg-names = "drv-0", "drv-1", "drv-2";
\t\tinterrupts = <GIC_SPI 3 IRQ_TYPE_LEVEL_HIGH>,
\t\t\t     <GIC_SPI 4 IRQ_TYPE_LEVEL_HIGH>,
\t\t\t     <GIC_SPI 5 IRQ_TYPE_LEVEL_HIGH>;

\t\tqcom,drv-id = <2>;
\t\tqcom,tcs-offset = <0xd00>;
\t\tqcom,tcs-config = <ACTIVE_TCS  3>,
\t\t\t\t  <SLEEP_TCS   2>,
\t\t\t\t  <WAKE_TCS    2>,
\t\t\t\t  <CONTROL_TCS 0>;

\t\tapps_bcm_voter: bcm-voter {
\t\t\tcompatible = "qcom,bcm-voter";
\t\t};

\t\trpmhcc: clock-controller {
\t\t\tcompatible = "qcom,kaanapali-rpmh-clk";
\t\t\t#clock-cells = <1>;
\t\t\tclocks = <&xo_board>;
\t\t\tclock-names = "xo";
\t\t};

\t\trpmhpd: power-controller {
\t\t\tcompatible = "qcom,kaanapali-rpmhpd";
\t\t\toperating-points-v2 = <&rpmhpd_opp_table>;
\t\t\t#power-domain-cells = <1>;

\t\t\trpmhpd_opp_table: opp-table {
\t\t\t\tcompatible = "operating-points-v2";

\t\t\t\trpmhpd_opp_ret: opp-16 {
\t\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_RETENTION>;
\t\t\t\t};

\t\t\t\trpmhpd_opp_low_svs_d3: opp-50 {
\t\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_LOW_SVS_D3>;
\t\t\t\t};

\t\t\t\trpmhpd_opp_low_svs_d2: opp-52 {
\t\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_LOW_SVS_D2>;
\t\t\t\t};

\t\t\t\trpmhpd_opp_low_svs_d1: opp-56 {
\t\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_LOW_SVS_D1>;
\t\t\t\t};

\t\t\t\trpmhpd_opp_low_svs: opp-64 {
\t\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_LOW_SVS>;
\t\t\t\t};

\t\t\t\trpmhpd_opp_low_svs_l1: opp-80 {
\t\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_LOW_SVS_L1>;
\t\t\t\t};

\t\t\t\trpmhpd_opp_svs: opp-128 {
\t\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_SVS>;
\t\t\t\t};

\t\t\t\trpmhpd_opp_svs_l0: opp-144 {
\t\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_SVS_L0>;
\t\t\t\t};

\t\t\t\trpmhpd_opp_svs_l1: opp-192 {
\t\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_SVS_L1>;
\t\t\t\t};

\t\t\t\trpmhpd_opp_svs_l2: opp-224 {
\t\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_SVS_L2>;
\t\t\t\t};

\t\t\t\trpmhpd_opp_nom: opp-256 {
\t\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_NOM>;
\t\t\t\t};

\t\t\t\trpmhpd_opp_nom_l1: opp-320 {
\t\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_NOM_L1>;
\t\t\t\t};

\t\t\t\trpmhpd_opp_turbo: opp-384 {
\t\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_TURBO>;
\t\t\t\t};

\t\t\t\trpmhpd_opp_turbo_l0: opp-400 {
\t\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_TURBO_L0>;
\t\t\t\t};

\t\t\t\trpmhpd_opp_turbo_l1: opp-416 {
\t\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_TURBO_L1>;
\t\t\t\t};

\t\t\t\trpmhpd_opp_turbo_l2: opp-432 {
\t\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_TURBO_L2>;
\t\t\t\t};

\t\t\t\trpmhpd_opp_turbo_l3: opp-448 {
\t\t\t\t\topp-level = <RPMH_REGULATOR_LEVEL_TURBO_L3>;
\t\t\t\t};
\t\t\t};
\t\t};

\t\tdcvs_fp: qcom,dcvs-fp {
\t\t\tcompatible = "qcom,dcvs-fp";
\t\t\tqcom,ddr-bcm-name = "MC4";
\t\t\tqcom,llcc-bcm-name = "SH5";
\t\t};
\t};"""

replace_once(DTSI, OLD_RSC, NEW_RSC, "alor.dtsi mainline apps_rsc + rpmhcc + rpmhpd")

# 4b. Add rpmhpd/dispcc/dsi-phy/scm headers, mainline LLCC, gxclkctl, and dispcc in alor.dtsi
OLD_DTSI_INC = """#include <dt-bindings/clock/qcom,aop-qmp.h>"""

NEW_DTSI_INC = """#include <dt-bindings/clock/qcom,aop-qmp.h>
#include <dt-bindings/power/qcom,rpmhpd.h>
#include <dt-bindings/clock/qcom,dsi-phy-28nm.h>
#include <dt-bindings/firmware/qcom,scm.h>
#include <dt-bindings/soc/qcom,gpr.h>
#include <dt-bindings/sound/qcom,q6dsp-lpass-ports.h>"""

replace_once(DTSI, OLD_DTSI_INC, NEW_DTSI_INC, "alor.dtsi include qcom,rpmhpd.h, dsi-phy, and qcom,scm.h")

OLD_DISPCC_INC = """#include <dt-bindings/clock/qcom,dispcc-canoe.h>"""
NEW_DISPCC_INC = """#include <dt-bindings/clock/qcom,kaanapali-dispcc.h>"""
replace_once(DTSI, OLD_DISPCC_INC, NEW_DISPCC_INC, "alor.dtsi switch to mainline kaanapali dispcc header")

OLD_DISPCC_NODE = """\tdispcc: clock-controller@9ba2000 {
\t\tcompatible = "qcom,alor-dispcc", "syscon";
\t\treg = <0x0 0x9ba2000 0x0 0x20000>;
\t\treg-name = "cc_base";
\t\tvdd_mm-supply = <&VDD_MM_LEVEL>;
\t\tvdd_mx-supply = <&VDD_MX_LEVEL>;
\t\tclocks = <&rpmhcc RPMH_CXO_CLK>,
\t\t\t <&rpmhcc RPMH_CXO_CLK_A>,
\t\t\t <&sleep_clk>,
\t\t\t <&gcc GCC_DISP_AHB_CLK>;
\t\tclock-names = "bi_tcxo",
\t\t\t      "bi_tcxo_ao",
\t\t\t      "sleep_clk",
\t\t\t      "iface";
\t\tqcom,disp_crm-crmc = <&dispcc_crm>;
\t\t#clock-cells = <1>;
\t\t#power-domain-cells = <1>;
\t\t#reset-cells = <1>;

\t\tdispcc_mx: clock-controller@9ba4000 {
\t\t\tcompatible = "qcom,canoe-dispcc_mx";
\t\t\tclocks = <&rpmhcc RPMH_CXO_CLK>,
\t\t\t\t <&sleep_clk>;
\t\t\tclock-names = "bi_tcxo",
\t\t\t\t      "sleep_clk";
\t\t\t#clock-cells = <1>;
\t\t};
\t};"""

NEW_DISPCC_NODE = """\tdispcc: clock-controller@9ba2000 {
\t\tcompatible = "qcom,kaanapali-dispcc";
\t\treg = <0x0 0x09ba2000 0x0 0x20000>;
\t\tclocks = <&rpmhcc RPMH_CXO_CLK>,
\t\t\t <&rpmhcc RPMH_CXO_CLK_A>,
\t\t\t <0>,
\t\t\t <&sleep_clk>;
\t\tpower-domains = <&rpmhpd RPMHPD_MMCX>;
\t\trequired-opps = <&rpmhpd_opp_low_svs>;
\t\t#clock-cells = <1>;
\t\t#power-domain-cells = <1>;
\t\t#reset-cells = <1>;
\t};"""

replace_once(DTSI, OLD_DISPCC_NODE, NEW_DISPCC_NODE, "alor.dtsi mainline kaanapali dispcc")

OLD_LLCC = """\tcache-controller@31800000 {
\t\tcompatible = "qcom,alor-llcc";
\t\treg = <0x0 0x31800000 0x0 0x200000>, <0x0 0x32800000 0x0 0x200000>,
\t\t\t<0x0 0x31C00000 0x0 0x200000>, <0x0 0x32C00000 0x0 0x200000>,
\t\t\t<0x0 0x34800000 0x0 0x200000>, <0x0 0x34C00000 0x0 0x200000>;
\t\treg-names = "llcc0_base", "llcc1_base", "llcc2_base",
\t\t\t"llcc3_base", "llcc_broadcast_or_base",
\t\t\t"llcc_broadcast_and_base";"""

NEW_LLCC = """\tcache-controller@31800000 {
\t\tcompatible = "qcom,kaanapali-llcc";
\t\treg = <0x0 0x31800000 0x0 0x200000>, <0x0 0x32800000 0x0 0x200000>,
\t\t\t<0x0 0x31C00000 0x0 0x200000>, <0x0 0x32C00000 0x0 0x200000>,
\t\t\t<0x0 0x34800000 0x0 0x200000>, <0x0 0x34C00000 0x0 0x200000>;
\t\treg-names = "llcc0_base", "llcc1_base", "llcc2_base",
\t\t\t"llcc3_base", "llcc_broadcast_base",
\t\t\t"llcc_broadcast_and_base";"""

replace_once(DTSI, OLD_LLCC, NEW_LLCC, "alor.dtsi mainline kaanapali LLCC")

OLD_GXCLK = """\tgxclkctl: clock-controller@3d68024 {
\t\tcompatible = "qcom,canoe-gx_clkctl";
\t\treg = <0x0 0x3d68024 0x0 0x8>;
\t\treg-name = "cc_base";
\t\tpower-domains = <&gpucc GPU_CC_CX_GDSC>;
\t\tvdd_gfx-supply = <&VDD_GFX_MXC_VOTER_LEVEL>;
\t\t#power-domain-cells = <1>;
\t};"""

NEW_GXCLK = """\tgxclkctl: clock-controller@3d64000 {
\t\tcompatible = "qcom,kaanapali-gxclkctl";
\t\treg = <0x0 0x03d64000 0x0 0x6000>;
\t\tpower-domains = <&rpmhpd RPMHPD_GFX>,
\t\t\t\t<&rpmhpd RPMHPD_GMXC>,
\t\t\t\t<&gpucc GPU_CC_CX_GDSC>;
\t\t#power-domain-cells = <1>;
\t};"""

replace_once(DTSI, OLD_GXCLK, NEW_GXCLK, "alor.dtsi mainline kaanapali gxclkctl")

OLD_GXDBG = """\tgxclkctldebugcc: syscon@3d64000 {
\t\tcompatible = "syscon";
\t\treg = <0x0 0x3d64000 0x0 0x5000>;
\t};"""

NEW_GXDBG = """\t/* gxclkctldebugcc replaced by mainline gxclkctl@3d64000 */"""

replace_once(DTSI, OLD_GXDBG, NEW_GXDBG, "alor.dtsi remove duplicate gxclkctldebugcc")

OLD_DBG_REF = """\t\tqcom,gxclkctl = <&gxclkctldebugcc>;"""
NEW_DBG_REF = """\t\t/* qcom,gxclkctl removed */"""

replace_once(DTSI, OLD_DBG_REF, NEW_DBG_REF, "alor.dtsi drop debugcc gxclkctldebugcc ref")

# 4c. Stage 6: Mainline IMEM SRAM (with IPA modem tables), RMTFS cleanup, IPA v5.5,
#     Modem MPSS PAS, ADSP PAS, and SOCCP PAS (early-boot PMIC GLINK / Battery)
OLD_IMEM = """\tqcom,msm-imem@14680000 {
\t\tcompatible = "qcom,msm-imem";
\t\treg = <0x0 0x14680000 0x0 0x1000>;
\t\tranges = <0x0 0x0 0x14680000 0x1000>;
\t\t#address-cells = <1>;
\t\t#size-cells = <1>;

\t\tmem_dump_table@10 {
\t\t\tcompatible = "qcom,msm-imem-mem_dump_table";
\t\t\treg = <0x10 0x8>;
\t\t};

\t\trestart_reason@65c {
\t\t\tcompatible = "qcom,msm-imem-restart_reason";
\t\t\treg = <0x65c 0x4>;
\t\t};

\t\tdload_type@1c {
\t\t\tcompatible = "qcom,msm-imem-dload-type";
\t\t\treg = <0x1c 0x4>;
\t\t};

\t\tboot_stats@6b0 {
\t\t\tcompatible = "qcom,msm-imem-boot_stats";
\t\t\treg = <0x6b0 0x20>;
\t\t};

\t\tkaslr_offset@6d0 {
\t\t\tcompatible = "qcom,msm-imem-kaslr_offset";
\t\t\treg = <0x6d0 0xc>;
\t\t};

\t\tpil@94c {
\t\t\tcompatible = "qcom,pil-reloc-info";
\t\t\treg = <0x94c 0xc8>;
\t\t};

\t\tpil@6dc {
\t\t\tcompatible = "qcom,msm-imem-pil-disable-timeout";
\t\t\treg = <0x6dc 0x4>;
\t\t};

\t\tdiag_dload@c8 {
\t\t\tcompatible = "qcom,msm-imem-diag-dload";
\t\t\treg = <0xc8 0xc8>;
\t\t};

\t\tmodem_dsm@c98 {
\t\t\tcompatible = "qcom,msm-imem-mss-dsm";
\t\t\treg = <0xc98 0x10>;
\t\t};

\t\tsys_dbg@af8 {
\t\t\tcompatible = "qcom,msm-imem-gpu-dump-skip";
\t\t\treg = <0xb0c 0x4>;
\t\t};
\t};"""

NEW_IMEM = """\tsram@14680000 {
\t\tcompatible = "qcom,kaanapali-imem", "mmio-sram";
\t\treg = <0x0 0x14680000 0x0 0x5000>;
\t\tranges = <0x0 0x0 0x14680000 0x5000>;
\t\tno-memory-wc;
\t\t#address-cells = <1>;
\t\t#size-cells = <1>;

\t\tminidump_config: minidump-sram@1c {
\t\t\treg = <0x1c 0x4>;
\t\t};

\t\tpil@94c {
\t\t\tcompatible = "qcom,pil-reloc-info";
\t\t\treg = <0x94c 0xc8>;
\t\t};

\t\tipa_modem_tables: modem-tables@3000 {
\t\t\treg = <0x3000 0x2000>;
\t\t};
\t};"""

replace_once(DTSI, OLD_IMEM, NEW_IMEM, "alor.dtsi mainline kaanapali IMEM SRAM with ipa_modem_tables")

OLD_RMTFS_UIO = """\tqcom,rmtfs_sharedmem@0 {
\t\tcompatible = "qcom,sharedmem-uio";
\t\treg = <0x0 0x0 0x0 0x400000>;
\t\treg-names = "rmtfs";
\t\tqcom,client-id = <0x00000001>;
\t};"""

NEW_RMTFS_UIO = """\t/* rmtfs_sharedmem replaced by mainline reserved-memory rmtfs_mem@d7c00000 */"""

replace_once(DTSI, OLD_RMTFS_UIO, NEW_RMTFS_UIO, "alor.dtsi drop downstream qcom,rmtfs_sharedmem")

OLD_MODEM_PAS = """\tmodem_pas: remoteproc-mss@04080000 {
\t\tcompatible = "qcom,alor-modem-pas";
\t\treg = <0x0 0x4080000 0x0 0x10000>;
\t\tstatus = "ok";

\t\tclocks = <&rpmhcc RPMH_CXO_CLK>;
\t\tclock-names = "xo";

\t\tcx-supply = <&VDD_CX_LEVEL>;
\t\tcx-uV-uA = <RPMH_REGULATOR_LEVEL_TURBO 100000>;
\t\tmx-supply = <&VDD_MODEM_LEVEL>;
\t\tmx-uV-uA = <RPMH_REGULATOR_LEVEL_NOM_L1 100000>;
\t\treg-names = "cx", "mx";

\t\tqcom,qmp = <&aoss_qmp>;

\t\tinterconnects = <&mc_virt MASTER_LLCC &mc_virt SLAVE_EBI1>,
\t\t\t\t<&aggre2_noc MASTER_CRYPTO &mc_virt SLAVE_EBI1>;
\t\tinterconnect-names = "rproc_ddr", "crypto_ddr";

\t\tfirmware-name = "modem.mdt", "modem_dtb.mdt";
\t\tmemory-region = <&mpss_mem &q6_mpss_dtb_mem &system_cma &dsm_partition_1_mem &dsm_partition_2_mem>;

\t\t/* Inputs from mss */
\t\tinterrupts-extended = <&intc GIC_SPI 264 IRQ_TYPE_EDGE_RISING>,
\t\t\t\t\t<&modem_smp2p_in 0 0>,
\t\t\t\t\t<&modem_smp2p_in 2 0>,
\t\t\t\t\t<&modem_smp2p_in 1 0>,
\t\t\t\t\t<&modem_smp2p_in 3 0>,
\t\t\t\t\t<&modem_smp2p_in 7 0>;

\t\tinterrupt-names = "wdog",
\t\t\t\t"fatal",
\t\t\t\t"handover",
\t\t\t\t"ready",
\t\t\t\t"stop-ack",
\t\t\t\t"shutdown-ack";

\t\t/* Outputs to mss */
\t\tqcom,smem-states = <&modem_smp2p_out 0>;
\t\tqcom,smem-state-names = "stop";

\t\tglink-edge {
\t\t\tqcom,remote-pid = <1>;
\t\t\ttransport = "smem";
\t\t\tmboxes = <&ipcc_mproc IPCC_MPROC_MPSS
\t\t\t\t  IPCC_MPROC_SIGNAL_GLINK_QMP>;
\t\t\tmbox-names = "mpss_smem";
\t\t\tinterrupt-parent = <&ipcc_mproc>;
\t\t\tinterrupts = <IPCC_MPROC_MPSS
\t\t\t\t      IPCC_MPROC_SIGNAL_GLINK_QMP
\t\t\t\t      IRQ_TYPE_EDGE_RISING>;

\t\t\tlabel = "modem";
\t\t\tqcom,glink-label = "mpss";

\t\t\tqcom,modem_qrtr {
\t\t\t\tqcom,glink-channels = "IPCRTR";
\t\t\t\tqcom,low-latency;
\t\t\t\tqcom,intents = <0x800  5
\t\t\t\t\t\t0x2000 3
\t\t\t\t\t\t0x4400 2>;
\t\t\t};

\t\t\tqcom,modem_ds {
\t\t\t\tqcom,glink-channels = "DS";
\t\t\t\tqcom,intents = <0x4000 0x2>;
\t\t\t};
\t\t};
\t};"""

NEW_MODEM_PAS = """\tipa: ipa@3f40000 {
\t\tcompatible = "qcom,kaanapali-ipa", "qcom,sm8550-ipa";

\t\tiommus = <&apps_smmu 0x4a0 0x0>,
\t\t\t <&apps_smmu 0x4a2 0x0>;
\t\treg = <0x0 0x03f40000 0x0 0x10000>,
\t\t      <0x0 0x03f50000 0x0 0x5000>,
\t\t      <0x0 0x03e04000 0x0 0xfc000>;
\t\treg-names = "ipa-reg",
\t\t\t    "ipa-shared",
\t\t\t    "gsi";

\t\tinterrupts-extended = <&intc GIC_SPI 655 IRQ_TYPE_LEVEL_HIGH>,
\t\t\t\t      <&intc GIC_SPI 432 IRQ_TYPE_LEVEL_HIGH>,
\t\t\t\t      <&smp2p_ipa_1_in 0 IRQ_TYPE_EDGE_RISING>,
\t\t\t\t      <&smp2p_ipa_1_in 1 IRQ_TYPE_EDGE_RISING>;
\t\tinterrupt-names = "ipa",
\t\t\t\t  "gsi",
\t\t\t\t  "ipa-clock-query",
\t\t\t\t  "ipa-setup-ready";

\t\tclocks = <&rpmhcc RPMH_IPA_CLK>;
\t\tclock-names = "core";

\t\tqcom,qmp = <&aoss_qmp>;

\t\tqcom,smem-states = <&smp2p_ipa_1_out 0>,
\t\t\t\t   <&smp2p_ipa_1_out 1>;
\t\tqcom,smem-state-names = "ipa-clock-enabled-valid",
\t\t\t\t\t"ipa-clock-enabled";

\t\tqcom,gsi-loader = "self";
\t\tmemory-region = <&ipa_gsi_mem>, <&ipa_iova_resv>;
\t\tsram = <&ipa_modem_tables>;
\t\tfirmware-name = "qcom/ipa_fws.mdt";

\t\tstatus = "okay";
\t};

\tmodem_pas: remoteproc-mss@04080000 {
\t\tcompatible = "qcom,kaanapali-mpss-pas", "qcom,sm8750-mpss-pas";
\t\treg = <0x0 0x04080000 0x0 0x10000>;

\t\tinterrupts-extended = <&intc GIC_SPI 264 IRQ_TYPE_EDGE_RISING>,
\t\t\t\t      <&modem_smp2p_in 0 IRQ_TYPE_EDGE_RISING>,
\t\t\t\t      <&modem_smp2p_in 1 IRQ_TYPE_EDGE_RISING>,
\t\t\t\t      <&modem_smp2p_in 2 IRQ_TYPE_EDGE_RISING>,
\t\t\t\t      <&modem_smp2p_in 3 IRQ_TYPE_EDGE_RISING>,
\t\t\t\t      <&modem_smp2p_in 7 IRQ_TYPE_EDGE_RISING>;
\t\tinterrupt-names = "wdog",
\t\t\t\t  "fatal",
\t\t\t\t  "ready",
\t\t\t\t  "handover",
\t\t\t\t  "stop-ack",
\t\t\t\t  "shutdown-ack";

\t\tclocks = <&rpmhcc RPMH_CXO_CLK>;
\t\tclock-names = "xo";

\t\tpower-domains = <&rpmhpd RPMHPD_CX>,
\t\t\t\t<&rpmhpd RPMHPD_MSS>;
\t\tpower-domain-names = "cx",
\t\t\t\t     "mss";

\t\tmemory-region = <&mpss_mem>, <&q6_mpss_dtb_mem>,
\t\t\t\t<&dsm_partition_1_mem>,
\t\t\t\t<&dsm_partition_2_mem>;
\t\tfirmware-name = "qcom/modem.mdt", "qcom/modem_dtb.mdt";

\t\tqcom,qmp = <&aoss_qmp>;

\t\tqcom,smem-states = <&modem_smp2p_out 0>;
\t\tqcom,smem-state-names = "stop";

\t\tstatus = "okay";

\t\tglink-edge {
\t\t\tinterrupts-extended = <&ipcc_mproc IPCC_MPROC_MPSS
\t\t\t\t\t\t     IPCC_MPROC_SIGNAL_GLINK_QMP
\t\t\t\t\t\t     IRQ_TYPE_EDGE_RISING>;
\t\t\tmboxes = <&ipcc_mproc IPCC_MPROC_MPSS
\t\t\t\t\tIPCC_MPROC_SIGNAL_GLINK_QMP>;
\t\t\tqcom,remote-pid = <1>;
\t\t\tlabel = "mpss";
\t\t};
\t};"""

replace_once(DTSI, OLD_MODEM_PAS, NEW_MODEM_PAS, "alor.dtsi mainline IPA v5.5 + Modem MPSS PAS")

OLD_ADSP_PAS = """\tadsp_pas: remoteproc-adsp@06800000 {
\t\tcompatible = "qcom,alor-adsp-pas";
\t\treg = <0x0 0x06800000 0x0 0x10000>;
\t\tstatus = "ok";

\t\tcx-supply = <&VDD_LPI_CX_LEVEL>;
\t\tcx-uV-uA = <RPMH_REGULATOR_LEVEL_NOM 0>;
\t\tmx-supply = <&VDD_LPI_MX_LEVEL>;
\t\tmx-uV-uA = <RPMH_REGULATOR_LEVEL_NOM 0>;
\t\treg-names = "cx", "mx";

\t\tclocks = <&rpmhcc RPMH_CXO_CLK>;
\t\tclock-names = "xo";

\t\tqcom,qmp = <&aoss_qmp>;

\t\tinterconnects = <&lpass_lpicx_noc MASTER_LPASS_PROC &mc_virt SLAVE_EBI1>,
\t\t\t\t<&aggre2_noc MASTER_CRYPTO &mc_virt SLAVE_EBI1>;
\t\tinterconnect-names = "rproc_ddr", "crypto_ddr";

\t\tfirmware-name = "adsp.mdt", "adsp_dtb.mdt";
\t\tmemory-region = <&adspslpi_mem &q6_adsp_dtb_mem>;

\t\t/* Inputs from ssc */
\t\tinterrupts-extended = <&pdc 6 IRQ_TYPE_EDGE_RISING>,
\t\t\t\t\t<&adsp_smp2p_in 0 0>,
\t\t\t\t\t<&adsp_smp2p_in 2 0>,
\t\t\t\t\t<&adsp_smp2p_in 1 0>,
\t\t\t\t\t<&adsp_smp2p_in 3 0>,
\t\t\t\t\t<&adsp_smp2p_in 7 0>;

\t\tinterrupt-names = "wdog",
\t\t\t\t"fatal",
\t\t\t\t"handover",
\t\t\t\t"ready",
\t\t\t\t"stop-ack",
\t\t\t\t"shutdown-ack";

\t\t/* Outputs to turing */
\t\tqcom,smem-states = <&adsp_smp2p_out 0>;
\t\tqcom,smem-state-names = "stop";

\t\tremoteproc_adsp_glink: glink-edge {
\t\t\tqcom,remote-pid = <2>;
\t\t\ttransport = "smem";
\t\t\tmboxes = <&ipcc_mproc IPCC_MPROC_LPASS
\t\t\t\t  IPCC_MPROC_SIGNAL_GLINK_QMP>;
\t\t\tmbox-names = "adsp_smem";
\t\t\tinterrupt-parent = <&ipcc_mproc>;
\t\t\tinterrupts = <IPCC_MPROC_LPASS
\t\t\t\t      IPCC_MPROC_SIGNAL_GLINK_QMP
\t\t\t\t      IRQ_TYPE_EDGE_RISING>;

\t\t\tlabel = "adsp";
\t\t\tqcom,glink-label = "lpass";

\t\t\tqcom,adsp_qrtr {
\t\t\t\tqcom,glink-channels = "IPCRTR";
\t\t\t\tqcom,net-id = <2>;
\t\t\t\tqcom,intents = <0x800  5
\t\t\t\t\t\t0x2000 3
\t\t\t\t\t\t0x4400 2>;

\t\t\t\tqcom,no-wake-svc = <0x190>;
\t\t\t};

\t\t\tqcom,msm_adspsleepmon_rpmsg {
\t\t\t\tcompatible = "qcom,msm-adspsleepmon-rpmsg";
\t\t\t\tqcom,glink-channels = "sleepmonglink-apps-adsp";
\t\t\t\tqcom,intents = <0x1000 8>;
\t\t\t};
\t\t};
\t};"""

NEW_ADSP_PAS = """\tadsp_pas: remoteproc-adsp@06800000 {
\t\tcompatible = "qcom,kaanapali-adsp-pas", "qcom,sm8550-adsp-pas";
\t\treg = <0x0 0x06800000 0x0 0x10000>;

\t\tinterrupts-extended = <&pdc 6 IRQ_TYPE_EDGE_RISING>,
\t\t\t\t      <&adsp_smp2p_in 0 IRQ_TYPE_EDGE_RISING>,
\t\t\t\t      <&adsp_smp2p_in 1 IRQ_TYPE_EDGE_RISING>,
\t\t\t\t      <&adsp_smp2p_in 2 IRQ_TYPE_EDGE_RISING>,
\t\t\t\t      <&adsp_smp2p_in 3 IRQ_TYPE_EDGE_RISING>,
\t\t\t\t      <&adsp_smp2p_in 7 IRQ_TYPE_EDGE_RISING>;
\t\tinterrupt-names = "wdog",
\t\t\t\t  "fatal",
\t\t\t\t  "ready",
\t\t\t\t  "handover",
\t\t\t\t  "stop-ack",
\t\t\t\t  "shutdown-ack";

\t\tclocks = <&rpmhcc RPMH_CXO_CLK>;
\t\tclock-names = "xo";

\t\tpower-domains = <&rpmhpd RPMHPD_LCX>,
\t\t\t\t<&rpmhpd RPMHPD_LMX>;
\t\tpower-domain-names = "lcx",
\t\t\t\t     "lmx";

\t\tmemory-region = <&adspslpi_mem>, <&q6_adsp_dtb_mem>;
\t\tfirmware-name = "qcom/adsp.mdt", "qcom/adsp_dtb.mdt";

\t\tinterconnects = <&avr_lpass_lpicx_noc 0 QCOM_ICC_TAG_ALWAYS
\t\t\t\t &avr_mc_virt 1 QCOM_ICC_TAG_ALWAYS>;

\t\tqcom,qmp = <&aoss_qmp>;

\t\tqcom,smem-states = <&adsp_smp2p_out 0>;
\t\tqcom,smem-state-names = "stop";

\t\tstatus = "okay";

\t\tremoteproc_adsp_glink: glink-edge {
\t\t\tinterrupts-extended = <&ipcc_mproc IPCC_MPROC_LPASS
\t\t\t\t\t\t     IPCC_MPROC_SIGNAL_GLINK_QMP
\t\t\t\t\t\t     IRQ_TYPE_EDGE_RISING>;
\t\t\tmboxes = <&ipcc_mproc IPCC_MPROC_LPASS
\t\t\t\t\tIPCC_MPROC_SIGNAL_GLINK_QMP>;
\t\t\tqcom,remote-pid = <2>;
\t\t\tlabel = "lpass";

\t\t\tfastrpc {
\t\t\t\tcompatible = "qcom,kaanapali-fastrpc";
\t\t\t\tqcom,glink-channels = "fastrpcglink-apps-dsp";
\t\t\t\tlabel = "adsp";
\t\t\t\t#address-cells = <1>;
\t\t\t\t#size-cells = <0>;

\t\t\t\tcompute-cb@3 {
\t\t\t\t\tcompatible = "qcom,fastrpc-compute-cb";
\t\t\t\t\treg = <3>;
\t\t\t\t\tiommus = <&apps_smmu 0x1003 0x80>, <&apps_smmu 0x1043 0x20>;
\t\t\t\t\tdma-coherent;
\t\t\t\t};

\t\t\t\tcompute-cb@4 {
\t\t\t\t\tcompatible = "qcom,fastrpc-compute-cb";
\t\t\t\t\treg = <4>;
\t\t\t\t\tiommus = <&apps_smmu 0x1004 0x80>, <&apps_smmu 0x1044 0x20>;
\t\t\t\t\tdma-coherent;
\t\t\t\t};

\t\t\t\tcompute-cb@5 {
\t\t\t\t\tcompatible = "qcom,fastrpc-compute-cb";
\t\t\t\t\treg = <5>;
\t\t\t\t\tiommus = <&apps_smmu 0x1005 0x80>, <&apps_smmu 0x1045 0x20>;
\t\t\t\t\tdma-coherent;
\t\t\t\t};

\t\t\t\tcompute-cb@6 {
\t\t\t\t\tcompatible = "qcom,fastrpc-compute-cb";
\t\t\t\t\treg = <6>;
\t\t\t\t\tiommus = <&apps_smmu 0x1006 0x80>, <&apps_smmu 0x1046 0x20>;
\t\t\t\t\tdma-coherent;
\t\t\t\t};

\t\t\t\tcompute-cb@7 {
\t\t\t\t\tcompatible = "qcom,fastrpc-compute-cb";
\t\t\t\t\treg = <7>;
\t\t\t\t\tiommus = <&apps_smmu 0x1007 0x40>, <&apps_smmu 0x1067 0x0>,
\t\t\t\t\t\t <&apps_smmu 0x1087 0x0>;
\t\t\t\t\tdma-coherent;
\t\t\t\t};
\t\t\t};
\t\t};
\t};"""

# 4c1b. Stage 8: audio GPR child (q6apm/q6prm) under the ADSP glink-edge
GPR_B64 = (
    "eNqtU11LwzAUfa6/IlTwaWVt0SFzDgcVKThXJj6HLAkzmCZZ0g1R/O8m/VyxfjyYl0tyz73nnntaz/O8rdLg/cRzB8tcoYJtOAXX"
    "wN/Z68hm/asqW905Ey8BfkZCUG4cDBGjIFLK9HBE5ogJm5/dZWuYrJaL9AGmCVwkj9n8GMhEQUXhOs0uohjEYZM9RYRoakyAKS+Z"
    "ZlGbMuyNdu+upO44QSqfAkP1gWF6EzXChpSV2GZmT9NtM+wiW8LlKnm6v4VpmjScllTuBQkIYn1mr9OitCwoLpgUQavfRwczRnvC"
    "pD+qsfYAPzf52K2uykFF/EZEpWJDLdMUlMG0Or4VEnCF7K4cuNU0OHK7RO+jT1jS/ZGsT8Nknu/L5mfuO4DGXkH4GoVhZMNlOO+E"
    "f4GcO0hnuhuqP9xuovSRpfHPllrskKXZetDS/zXNcmM8BZhLbP8QKQotOaf6l3Xaqtq7svDYvbpT41w8tKQqfALuNPvD"
)
_gpr = zlib.decompress(base64.b64decode(GPR_B64)).decode()
NEW_ADSP_PAS = NEW_ADSP_PAS.replace(	"\t\t\t};\n\t\t};\n\t};",
	"\t\t\t};\n" + _gpr + "\n\t\t};\n\t};")

replace_once(DTSI, OLD_ADSP_PAS, NEW_ADSP_PAS, "alor.dtsi mainline ADSP PAS")

# 4c3. AVR: mainline kaanapali ICC providers so the ADSP can vote LPASS -> EBI
ICC_NODES = """
/* AVR: mainline kaanapali interconnect providers (ADSP LPASS DDR vote) */
&soc {
	avr_mc_virt: interconnect-mc-virt {
		compatible = "qcom,molokai-mc-virt";
		#interconnect-cells = <2>;
		qcom,bcm-voters = <&apps_bcm_voter>;
	};

	avr_lpass_lpicx_noc: icc@7420000 {
		compatible = "qcom,molokai-lpass-lpicx-noc";
		reg = <0x0 0x07420000 0x0 0x44080>;
		qcom,bcm-voters = <&apps_bcm_voter>;
		#interconnect-cells = <2>;
	};

	avr_lpass_lpiaon_noc: icc@7400000 {
		compatible = "qcom,molokai-lpass-lpiaon-noc";
		reg = <0x0 0x07400000 0x0 0x19080>;
		qcom,bcm-voters = <&apps_bcm_voter>;
		#interconnect-cells = <2>;
	};

	avr_lpass_ag_noc: icc@7f40000 {
		compatible = "qcom,molokai-lpass-ag-noc";
		reg = <0x0 0x07f40000 0x0 0xe080>;
		qcom,bcm-voters = <&apps_bcm_voter>;
		#interconnect-cells = <2>;
	};

	avr_gem_noc: icc@31100000 {
		compatible = "qcom,molokai-gem-noc";
		reg = <0x0 0x31100000 0x0 0x153080>;
		qcom,bcm-voters = <&apps_bcm_voter>;
		#interconnect-cells = <2>;
	};
};
"""

_dts = DTS.read_text(encoding="utf-8")
if "avr_lpass_lpicx_noc" not in _dts:
    DTS.write_text(_dts + ICC_NODES, encoding="utf-8")

# 4c4. Stage 8: audio SoC block (LPASS macros + SWRs) and sound card / codec
AUDIO_DTS_B64 = (
    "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"
)
_audio = zlib.decompress(base64.b64decode(AUDIO_DTS_B64)).decode()
_dts = DTS.read_text(encoding="utf-8")
if "avr_audio_1p8" not in _dts:
    DTS.write_text(_dts + _audio, encoding="utf-8")

# --- fix53+fix58: switch dual PID 0x2329 stereo amps to aw88461 (0x23xx gen) with stock ACF + L/R prefixes ---
replace_once(
    DTS,
    """	aw88261_a: aw88261@34 {
		compatible = "awinic,aw88261";
		reg = <0x34>;""",
    """	aw88261_a: aw88261@34 {
		compatible = "awinic,aw88461";
		reg = <0x34>;
		sound-name-prefix = "Left";
		firmware-name = "aw88261_acf.bin";""",
    "alor-avr-base.dts aw88261_a aw88461 Left sound-name-prefix + firmware-name",
)
replace_once(
    DTS,
    """	aw88261_b: aw88261@35 {
		compatible = "awinic,aw88261";
		reg = <0x35>;""",
    """	aw88261_b: aw88261@35 {
		compatible = "awinic,aw88461";
		reg = <0x35>;
		sound-name-prefix = "Right";
		firmware-name = "aw88261_acf.bin";""",
    "alor-avr-base.dts aw88261_b aw88461 Right sound-name-prefix + firmware-name",
)

# --- fix54: Y70 has no WCD939x chip on board (only dual aw88261 I2S speakers + VA DMICs);
# removing phantom wcd939x prevents -110 timeout from aborting snd-sc8280xp card probe ---
replace_once(
    DTS,
    """&swr1 {
	wcd_rx: codec@0,4 {
		compatible = "sdw20217010e00";
		reg = <0 4>;
		qcom,rx-port-mapping = <1 2 3 4 5 9>;
	};
};

&swr2 {
	wcd_tx: codec@0,3 {
		compatible = "sdw20217010e00";
		reg = <0 3>;
		qcom,tx-port-mapping = <2 2 3 4>;
	};
};

/ {
	sound {
		compatible = "qcom,kaanapali-sndcard", "qcom,sm8450-sndcard";
		model = "Lenovo Legion Y70";

		pinctrl-0 = <&i2s0_sck_active>, <&i2s0_ws_active>,
			    <&i2s0_sd0_active>, <&i2s0_sd1_active>;
		pinctrl-names = "default";

		audio-routing = "IN1_HPHL", "HPHL_OUT",
				"IN2_HPHR", "HPHR_OUT",
				"AMIC2", "MIC BIAS2",
				"VA DMIC0", "MIC BIAS1",
				"VA DMIC1", "MIC BIAS1",
				"VA DMIC2", "MIC BIAS3",
				"VA DMIC3", "MIC BIAS3",
				"TX SWR_INPUT1", "ADC2_OUTPUT";

		va-dai-link {
			link-name = "VA Capture";

			codec {
				sound-dai = <&lpass_vamacro 0>;
			};

			cpu {
				sound-dai = <&q6apmbedai VA_CODEC_DMA_TX_0>;
			};

			platform {
				sound-dai = <&q6apm>;
			};
		};

		primary-i2s-dai-link {
			link-name = "Primary MI2S Playback";

			cpu {
				sound-dai = <&q6apmbedai PRIMARY_MI2S_RX>;
			};

			codec {
				sound-dai = <&aw88261_a>, <&aw88261_b>;
			};

			platform {
				sound-dai = <&q6apm>;
			};
		};

		wcd-capture-dai-link {
			link-name = "WCD Capture";

			codec {
				sound-dai = <&wcd939x 1>, <&swr2 0>, <&lpass_txmacro 0>;
			};

			cpu {
				sound-dai = <&q6apmbedai TX_CODEC_DMA_TX_3>;
			};

			platform {
				sound-dai = <&q6apm>;
			};
		};

		wcd-playback-dai-link {
			link-name = "WCD Playback";

			codec {
				sound-dai = <&wcd939x 0>, <&swr1 0>, <&lpass_rxmacro 0>;
			};

			cpu {
				sound-dai = <&q6apmbedai RX_CODEC_DMA_RX_0>;
			};

			platform {
				sound-dai = <&q6apm>;
			};
		};
	};

	wcd939x: audio-codec {
		compatible = "qcom,wcd9395-codec", "qcom,wcd9390-codec";

		pinctrl-0 = <&avr_wcd_default>;
		pinctrl-names = "default";

		qcom,micbias1-microvolt = <1800000>;
		qcom,micbias2-microvolt = <1800000>;
		qcom,micbias3-microvolt = <1800000>;
		qcom,micbias4-microvolt = <1800000>;
		qcom,mbhc-buttons-vthreshold-microvolt = <75000 150000 237000 500000
							  500000 500000 500000 500000>;
		qcom,mbhc-headset-vthreshold-microvolt = <1700000>;
		qcom,mbhc-headphone-vthreshold-microvolt = <50000>;
		qcom,rx-device = <&wcd_rx>;
		qcom,tx-device = <&wcd_tx>;

		reset-gpios = <&tlmm 161 GPIO_ACTIVE_LOW>;

		vdd-buck-supply = <&avr_audio_1p8>;
		vdd-rxtx-supply = <&avr_audio_1p8>;
		vdd-io-supply = <&avr_audio_1p8>;
		vdd-mic-bias-supply = <&avr_audio_bob>;
		vdd-px-supply = <&avr_audio_1p2>;

		#sound-dai-cells = <1>;
	};
};""",
    """/ {
	sound {
		compatible = "qcom,kaanapali-sndcard", "qcom,sm8450-sndcard";
		model = "Lenovo Legion Y70";

		pinctrl-0 = <&lpi_i2s2_default>;
		pinctrl-names = "default";

		va-dai-link {
			link-name = "VA Capture";

			codec {
				sound-dai = <&lpass_vamacro 0>;
			};

			cpu {
				sound-dai = <&q6apmbedai VA_CODEC_DMA_TX_0>;
			};

			platform {
				sound-dai = <&q6apm>;
			};
		};

		primary-i2s-dai-link {
			link-name = "Primary MI2S Playback";
			convert-sample-format = "s32_le";

			cpu {
				sound-dai = <&q6apmbedai PRIMARY_MI2S_RX>;
			};

			codec {
				sound-dai = <&aw88261_a>, <&aw88261_b>;
			};

			platform {
				sound-dai = <&q6apm>;
			};
		};
	};
};

&lpass_tlmm {
	lpi_i2s2_default: lpi-i2s2-default-state {
		clk-pins {
			pins = "gpio10";
			function = "i2s2_clk";
			drive-strength = <8>;
			bias-disable;
			output-high;
		};

		ws-pins {
			pins = "gpio11";
			function = "i2s2_ws";
			drive-strength = <8>;
			bias-disable;
			output-high;
		};

		data-pins {
			pins = "gpio15", "gpio16";
			function = "i2s2_data";
			drive-strength = <8>;
			bias-disable;
			output-high;
		};
	};
};

&q6apmbedai {
	#address-cells = <1>;
	#size-cells = <0>;

	dai@10 {
		reg = <PRIMARY_MI2S_RX>;
		clocks = <&q6prmcc LPASS_CLK_ID_SPEAKER_I2S_IBIT LPASS_CLK_ATTRIBUTE_COUPLE_NO>;
		clock-names = "bclk";
	};
};""",
    "alor-avr-base.dts wire dual aw88261 to LPAIF_WSA lpi_i2s2 and SPEAKER_I2S_IBIT",
)

OLD_SOCCP_PAS = """\tsoccp_pas: remoteproc-soccp@a3380000 {
\t\tcompatible = "qcom,alor-soccp-pas";
\t\treg = <0x0 0xa3380000 0x0 0x10000>;
\t\tstatus = "ok";

\t\tcx-supply = <&VDD_CX_LEVEL>;
\t\tcx-uV-uA = <RPMH_REGULATOR_LEVEL_LOW_SVS 0>;
\t\tmx-supply = <&VDD_MX_LEVEL>;
\t\tmx-uV-uA = <RPMH_REGULATOR_LEVEL_LOW_SVS 0>;
\t\treg-names = "cx", "mx";

\t\tclocks = <&rpmhcc RPMH_CXO_CLK>;
\t\tclock-names = "xo";

\t\tinterconnects = <&aggre2_noc MASTER_SOCCP_PROC &mc_virt SLAVE_EBI1>,
\t\t\t\t<&gem_noc MASTER_APPSS_PROC &cnoc_main SLAVE_SOCCP>;

\t\tinterconnect-names = "rproc_ddr", "rproc_cnoc";

\t\tfirmware-name = "soccp.mbn", "soccp_dtb.mbn";

\t\tmemory-region = <&soccp_mem &soccp_dtb_mem>;

\t\t/* Inputs from SOCCP */
\t\tinterrupts-extended = <&intc GIC_SPI 167 IRQ_TYPE_EDGE_RISING>,
\t\t\t\t\t<&soccp_smp2p_in 0 0>,
\t\t\t\t\t<&soccp_smp2p_in 1 0>,
\t\t\t\t\t<&soccp_smp2p_in 3 0>,
\t\t\t\t\t<&soccp_smp2p_in 2 0>,
\t\t\t\t\t<&soccp_smp2p_in 9 0>,
\t\t\t\t\t<&soccp_smp2p_in 10 0>;

\t\tinterrupt-names = "wdog",
\t\t\t\t"fatal",
\t\t\t\t"ready",
\t\t\t\t"stop-ack",
\t\t\t\t"handover",
\t\t\t\t"pong",
\t\t\t\t"wake-ack";

\t\t/* Outputs to soccp */
\t\tqcom,smem-states = <&soccp_smp2p_out 0>, <&soccp_smp2p_out 10>, <&soccp_smp2p_out 9>, <&soccp_smp2p_out 8>;
\t\tqcom,smem-state-names = "stop", "wakeup", "sleep", "ping";

\t\tglink-edge {
\t\t\tqcom,remote-pid = <19>;
\t\t\ttransport = "smem";
\t\t\tmboxes = <&ipcc_mproc IPCC_MPROC_SOCCP
\t\t\t\t  IPCC_MPROC_SIGNAL_GLINK_QMP>;
\t\t\tmbox-names = "soccp_smem";
\t\t\tinterrupt-parent = <&ipcc_mproc>;
\t\t\tinterrupts = <IPCC_MPROC_SOCCP
\t\t\t\t      IPCC_MPROC_SIGNAL_GLINK_QMP
\t\t\t\t      IRQ_TYPE_EDGE_RISING>;

\t\t\tlabel = "soccp";
\t\t\tqcom,glink-label = "soccp";

\t\t\tqcom,soccp_qrtr {
\t\t\t\tqcom,glink-channels = "IPCRTR";
\t\t\t\tqcom,intents = <0x800  5
\t\t\t\t\t\t0x2000 3
\t\t\t\t\t\t0x4400 2>;
\t\t\t};

\t\t\tqcom,pmic_glink_rpmsg {
\t\t\t\tqcom,glink-channels = "PMIC_RTR_SOCCP_APPS";
\t\t\t};

\t\t\tqcom,pmic_glink_log_rpmsg {
\t\t\t\tqcom,glink-channels = "PMIC_LOGS_SOCCP_APPS";
\t\t\t\tqcom,intents = <0x800 5
\t\t\t\t\t\t0xc00 3
\t\t\t\t\t\t0x2000 1>;
\t\t\t};
\t\t};
\t};"""

NEW_SOCCP_PAS = """\tsoccp_pas: remoteproc-soccp@a3380000 {
\t\tcompatible = "qcom,kaanapali-soccp-pas";
\t\treg = <0x0 0xa3380000 0x0 0x10000>;

\t\tinterrupts-extended = <&intc GIC_SPI 167 IRQ_TYPE_EDGE_RISING>,
\t\t\t\t      <&soccp_smp2p_in 0 IRQ_TYPE_EDGE_RISING>,
\t\t\t\t      <&soccp_smp2p_in 1 IRQ_TYPE_EDGE_RISING>,
\t\t\t\t      <&soccp_smp2p_in 2 IRQ_TYPE_EDGE_RISING>,
\t\t\t\t      <&soccp_smp2p_in 3 IRQ_TYPE_EDGE_RISING>,
\t\t\t\t      <&soccp_smp2p_in 9 IRQ_TYPE_EDGE_RISING>;
\t\tinterrupt-names = "wdog",
\t\t\t\t  "fatal",
\t\t\t\t  "ready",
\t\t\t\t  "handover",
\t\t\t\t  "stop-ack",
\t\t\t\t  "pong";

\t\tclocks = <&rpmhcc RPMH_CXO_CLK>;
\t\tclock-names = "xo";

\t\tpower-domains = <&rpmhpd RPMHPD_CX>,
\t\t\t\t<&rpmhpd RPMHPD_MX>;
\t\tpower-domain-names = "cx",
\t\t\t\t     "mx";

\t\tmemory-region = <&soccp_mem>, <&soccp_dtb_mem>;

\t\tqcom,smem-states = <&soccp_smp2p_out 0>,
\t\t\t\t   <&soccp_smp2p_out 8>;
\t\tqcom,smem-state-names = "stop",
\t\t\t\t\t"ping";

\t\tstatus = "okay";

\t\tglink-edge {
\t\t\tinterrupts-extended = <&ipcc_mproc IPCC_MPROC_SOCCP
\t\t\t\t\t\t     IPCC_MPROC_SIGNAL_GLINK_QMP
\t\t\t\t\t\t     IRQ_TYPE_EDGE_RISING>;
\t\t\tmboxes = <&ipcc_mproc IPCC_MPROC_SOCCP
\t\t\t\t\tIPCC_MPROC_SIGNAL_GLINK_QMP>;
\t\t\tqcom,remote-pid = <19>;
\t\t\tlabel = "soccp";
\t\t};
\t};"""

replace_once(DTSI, OLD_SOCCP_PAS, NEW_SOCCP_PAS, "alor.dtsi mainline SOCCP PAS (early-boot)")

# 4c2. Molokai (SM8845) ADSP: the bootloader may have started it already, so try
#      the PAS late-attach path (early_boot) instead of unconditionally resetting it.
OLD_PAS_TABLE = "static const struct of_device_id qcom_pas_of_match[] = {"

NEW_PAS_TABLE = """static const struct qcom_pas_data molokai_adsp_resource = {
\t.crash_reason_smem = 423,
\t.firmware_name = "adsp.mdt",
\t.dtb_firmware_name = "adsp_dtb.mdt",
\t.pas_id = 1,
\t.dtb_pas_id = 0x24,
\t.minidump_id = 5,
\t.auto_boot = true,
\t.early_boot = true,
\t.proxy_pd_names = (char*[]){
\t\t"lcx",
\t\t"lmx",
\t\tNULL
\t},
\t.load_state = "adsp",
\t.ssr_name = "lpass",
\t.sysmon_name = "adsp",
\t.ssctl_id = 0x14,
\t.smem_host_id = 2,
};

static const struct of_device_id qcom_pas_of_match[] = {"""

replace_once(Q6V5_PAS_C, OLD_PAS_TABLE, NEW_PAS_TABLE, "q6v5_pas.c add molokai_adsp_resource (early_boot)")

OLD_PAS_MATCH = '\t{ .compatible = "qcom,sm8750-mpss-pas", .data = &sm8750_mpss_resource },\n'
NEW_PAS_MATCH = (OLD_PAS_MATCH +
    '\t{ .compatible = "qcom,molokai-adsp-pas", .data = &molokai_adsp_resource },\n')

replace_once(Q6V5_PAS_C, OLD_PAS_MATCH, NEW_PAS_MATCH, "q6v5_pas.c add qcom,molokai-adsp-pas match")

# 4d. Add qcom,alor (SM8845) to Qualcomm PD-Mapper using kaanapali_domains
OLD_PD_MAPPER = """\t{ .compatible = "qcom,kaanapali", .data = kaanapali_domains, },"""

NEW_PD_MAPPER = """\t{ .compatible = "qcom,alor", .data = kaanapali_domains, },
\t{ .compatible = "qcom,kaanapali", .data = kaanapali_domains, },"""

replace_once(PD_MAPPER_C, OLD_PD_MAPPER, NEW_PD_MAPPER, "qcom_pd_mapper.c add qcom,alor match")

# 5. Keep USB GDSCs registered in gcc-alor.c (remove downstream CAF nulling)
OLD_GDSC = """\tgcc_alor_gdscs[GCC_USB30_PRIM_GDSC] = NULL;
\tgcc_alor_gdscs[GCC_USB3_PHY_GDSC] = NULL;"""

NEW_GDSC = """\t/* Keep USB GDSCs registered for mainline dwc3-qcom */"""

replace_once(GCC_C, OLD_GDSC, NEW_GDSC, "gcc-alor.c retain USB GDSCs")

# 5b. Add Molokai (SM8845) GPUCC support to gpucc-kaanapali.c
OLD_GPUCC_INC = """#include <linux/module.h>
#include <linux/platform_device.h>"""

NEW_GPUCC_INC = """#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>"""

replace_once(GPUCC_C, OLD_GPUCC_INC, NEW_GPUCC_INC, "gpucc-kaanapali.c include of.h")

OLD_GPUCC_PLL = """\t.user_ctl_val = 0x00000408,
\t.user_ctl_hi_val = 0x00000002,
};

static struct clk_alpha_pll gpu_cc_pll0 = {"""

NEW_GPUCC_PLL = """\t.user_ctl_val = 0x00000408,
\t.user_ctl_hi_val = 0x00000002,
};

/* Molokai (SM8845 / alor) needs a different PLL0 configuration */
static const struct alpha_pll_config molokai_gpu_cc_pll0_config = {
\t.l = 0x31,
\t.cal_l = 0x48,
\t.alpha = 0x7aaa,
\t.config_ctl_val = 0x25c400e7,
\t.config_ctl_hi_val = 0x0a8060e0,
\t.config_ctl_hi1_val = 0xf51dea20,
\t.user_ctl_val = 0x00000408,
\t.user_ctl_hi_val = 0x00000002,
};

static struct clk_alpha_pll gpu_cc_pll0 = {"""

replace_once(GPUCC_C, OLD_GPUCC_PLL, NEW_GPUCC_PLL, "gpucc-kaanapali.c Molokai PLL0 config")

OLD_GPUCC_PROBE = """static const struct of_device_id gpu_cc_kaanapali_match_table[] = {
\t{ .compatible = "qcom,kaanapali-gpucc" },
\t{ }
};
MODULE_DEVICE_TABLE(of, gpu_cc_kaanapali_match_table);

static int gpu_cc_kaanapali_probe(struct platform_device *pdev)
{
\treturn qcom_cc_probe(pdev, &gpu_cc_kaanapali_desc);
}"""

NEW_GPUCC_PROBE = """static const struct of_device_id gpu_cc_kaanapali_match_table[] = {
\t{ .compatible = "qcom,kaanapali-gpucc" },
\t{ .compatible = "qcom,molokai-gpucc" },
\t{ }
};
MODULE_DEVICE_TABLE(of, gpu_cc_kaanapali_match_table);

static int gpu_cc_kaanapali_probe(struct platform_device *pdev)
{
\tif (of_device_is_compatible(pdev->dev.of_node, "qcom,molokai-gpucc")) {
\t\tgpu_cc_pll0.config = &molokai_gpu_cc_pll0_config;

\t\tgpu_cc_cx_accu_shift_clk.halt_reg = 0x9108;
\t\tgpu_cc_cx_accu_shift_clk.clkr.enable_reg = 0x9108;
\t\tgpu_cc_dpm_clk.halt_reg = 0x910c;
\t\tgpu_cc_dpm_clk.clkr.enable_reg = 0x910c;
\t\tgpu_cc_memnoc_gfx_clk.halt_reg = 0x90f0;
\t\tgpu_cc_memnoc_gfx_clk.clkr.enable_reg = 0x90f0;
\t}

\treturn qcom_cc_probe(pdev, &gpu_cc_kaanapali_desc);
}"""

replace_once(GPUCC_C, OLD_GPUCC_PROBE, NEW_GPUCC_PROBE, "gpucc-kaanapali.c Molokai match + register shifts")

# 5c. Add Adreno 829 (gen8_9_0) support + GMxC fallback to drm/msm
OLD_ADRENO_H = """static inline int adreno_is_a830(struct adreno_gpu *gpu)"""

NEW_ADRENO_H = """static inline int adreno_is_a829(struct adreno_gpu *gpu)
{
\treturn gpu->info->chip_ids[0] == 0x44030a20;
}

static inline int adreno_is_a830(struct adreno_gpu *gpu)"""

replace_once(ADRENO_H, OLD_ADRENO_H, NEW_ADRENO_H, "adreno_gpu.h adreno_is_a829")

OLD_GMU_STOP = """\tif (adreno_is_a840(adreno_gpu))
\t\tbitmask = BIT(30);"""

NEW_GMU_STOP = """\tif (adreno_is_a829(adreno_gpu) || adreno_is_a840(adreno_gpu))
\t\tbitmask = BIT(30);"""

replace_once(GMU_C, OLD_GMU_STOP, NEW_GMU_STOP, "a6xx_gmu.c A829 RSC bit 30")

OLD_GMU_GMXC = """\tconst char *sec_id;
\tconst u16 *gmxc;
\tint ret;

\tgmxc = cmd_db_read_aux_data("gmxc.lvl", NULL);
\tif (gmxc == ERR_PTR(-EPROBE_DEFER))
\t\treturn -EPROBE_DEFER;

\t/* If GMxC is present, prefer that as secondary rail for GX votes */
\tsec_id = IS_ERR_OR_NULL(gmxc) ? "mx.lvl" : "gmxc.lvl";"""

NEW_GMU_GMXC = """\tconst char *sec_id;
\tconst u16 *gmxc;
\tsize_t gmxc_len = 0;
\tint ret;

\tgmxc = cmd_db_read_aux_data("gmxc.lvl", &gmxc_len);
\tif (gmxc == ERR_PTR(-EPROBE_DEFER))
\t\treturn -EPROBE_DEFER;

\t/* Fall back to MX when GMxC is listed without any non-zero levels (Molokai) */
\tif (!IS_ERR_OR_NULL(gmxc)) {
\t\tsize_t gmxc_cnt = gmxc_len >> 1;

\t\twhile (gmxc_cnt && !gmxc[gmxc_cnt - 1])
\t\t\tgmxc_cnt--;
\t\tif (!gmxc_cnt)
\t\t\tgmxc = NULL;
\t}

\t/* If GMxC is present with valid levels, prefer it as secondary rail */
\tsec_id = IS_ERR_OR_NULL(gmxc) ? "mx.lvl" : "gmxc.lvl";"""

replace_once(GMU_C, OLD_GMU_GMXC, NEW_GMU_GMXC, "a6xx_gmu.c empty GMxC fallback to MX")

OLD_CAT_REGS = """\t{ REG_A8XX_VPC_FLATSHADE_MODE_CNTL, 0x00000001, BIT(PIPE_BV) | BIT(PIPE_BR) },
\t{ },
};

static const u32 a840_protect_regs[] = {"""

NEW_CAT_REGS = """\t{ REG_A8XX_VPC_FLATSHADE_MODE_CNTL, 0x00000001, BIT(PIPE_BV) | BIT(PIPE_BR) },
\t{ },
};

static const struct adreno_reglist_pipe a829_nonctxt_regs[] = {
\t{ REG_A8XX_CP_SMMU_STREAM_ID_LPAC, 0x00000101, BIT(PIPE_NONE) },
\t{ REG_A8XX_GRAS_DBG_ECO_CNTL, 0x00000800, BIT(PIPE_BV) | BIT(PIPE_BR) },
\t{ REG_A8XX_GRAS_TSEFE_DBG_ECO_CNTL, 0x00200000, BIT(PIPE_BV) | BIT(PIPE_BR) },
\t{ REG_A6XX_PC_AUTO_VERTEX_STRIDE, 0x00000001, BIT(PIPE_BV) | BIT(PIPE_BR) },
\t{ REG_A8XX_PC_VIS_STREAM_CNTL, 0x10010000, BIT(PIPE_BV) | BIT(PIPE_BR) },
\t{ REG_A8XX_PC_CONTEXT_SWITCH_STABILIZE_CNTL_1, 0x00000002, BIT(PIPE_BV) | BIT(PIPE_BR) },
\t{ REG_A8XX_PC_CHICKEN_BITS_1, 0x00000003, BIT(PIPE_BV) | BIT(PIPE_BR) },
\t{ REG_A8XX_PC_CHICKEN_BITS_2, 0x00000200, BIT(PIPE_BV) | BIT(PIPE_BR) },
\t{ REG_A8XX_PC_CHICKEN_BITS_3, 0x00500000, BIT(PIPE_BV) | BIT(PIPE_BR) },
\t{ REG_A8XX_PC_CHICKEN_BITS_4, 0x00500050, BIT(PIPE_BV) | BIT(PIPE_BR) },
\t/* Disable Dead Draw Merge scheme on RB-HLSQ */
\t{ REG_A6XX_RB_RBP_CNTL, BIT(5), BIT(PIPE_BV) | BIT(PIPE_BR) },
\t{ REG_A7XX_RB_CCU_CNTL, 0x00000068, BIT(PIPE_BR) },
\t/* Partially enable perf clear, Disable DINT to c/z be data forwarding */
\t{ REG_A7XX_RB_CCU_DBG_ECO_CNTL, 0x00002200, BIT(PIPE_BR) },
\t{ REG_A8XX_RB_GC_GMEM_PROTECT, 0x02600000, BIT(PIPE_BR) },
\t{ REG_A8XX_RB_RESOLVE_PREFETCH_CNTL, 0x00000007, BIT(PIPE_BR) },
\t{ REG_A8XX_RB_CMP_DBG_ECO_CNTL, 0x00004000, BIT(PIPE_BR) },
\t{ REG_A8XX_RBBM_NC_MODE_CNTL, 0x00000001, BIT(PIPE_NONE) },
\t{ REG_A8XX_RBBM_SLICE_NC_MODE_CNTL, 0x00000001, BIT(PIPE_NONE) },
\t{ REG_A8XX_RBBM_POWER_UP_RESET_SW_OVERRIDE, 0x70809060, BIT(PIPE_NONE) },
\t{ REG_A8XX_RBBM_POWER_UP_RESET_SW_BV_OVERRIDE, 0x30000000, BIT(PIPE_NONE) },
\t{ REG_A8XX_RBBM_WAIT_IDLE_CLOCKS_CNTL, 0x00000030, BIT(PIPE_NONE) },
\t{ REG_A8XX_RBBM_WAIT_IDLE_CLOCKS_CNTL2, 0x00000030, BIT(PIPE_NONE) },
\t{ REG_A8XX_RBBM_INTERFACE_HANG_INT_CNTL, 0x0fffffff, BIT(PIPE_NONE) },
\t{ REG_A8XX_RBBM_GBIF_CLIENT_QOS_CNTL, 0x22122212, BIT(PIPE_NONE) },
\t{ REG_A8XX_RBBM_CGC_P2S_CNTL, 0x00000040, BIT(PIPE_NONE) },
\t/* Disable mode_switch optimization in UMAS */
\t{ REG_A6XX_SP_CHICKEN_BITS, BIT(24) | BIT(26), BIT(PIPE_NONE) },
\t/* Disable LPAC large-LM mode */
\t{ REG_A8XX_SP_SS_CHICKEN_BITS_0, BIT(3), BIT(PIPE_NONE) },
\t/* Disable PS out of order retire */
\t{ REG_A7XX_SP_CHICKEN_BITS_2, 0x00c21800, BIT(PIPE_NONE) },
\t{ REG_A7XX_SP_CHICKEN_BITS_3, 0x00300000, BIT(PIPE_NONE) },
\t/* Disable SP2TP info attribute */
\t{ REG_A8XX_SP_CHICKEN_BITS_4, 0x00000002, BIT(PIPE_NONE) },
\t{ REG_A6XX_SP_PERFCTR_SHADER_MASK, 0x0000003f, BIT(PIPE_NONE) },
\t{ REG_A7XX_SP_HLSQ_DBG_ECO_CNTL, BIT(14), BIT(PIPE_NONE) },
\t/* Ignore HLSQ shared constant feedback from SP */
\t{ REG_A7XX_SP_HLSQ_DBG_ECO_CNTL_1, BIT(17), BIT(PIPE_NONE) },
\t/* Disable CS dead batch merge */
\t{ REG_A7XX_SP_HLSQ_DBG_ECO_CNTL_2, BIT(24), BIT(PIPE_NONE) },
\t{ REG_A8XX_SP_HLSQ_DBG_ECO_CNTL_3, BIT(7), BIT(PIPE_NONE) },
\t{ REG_A7XX_SP_HLSQ_TIMEOUT_THRESHOLD_DP, 0x00000080, BIT(PIPE_NONE) },
\t{ REG_A7XX_SP_READ_SEL, 0x0001ff00, BIT(PIPE_NONE) },
\t{ REG_A6XX_TPL1_DBG_ECO_CNTL, 0x10100000, BIT(PIPE_NONE) },
\t/* BIT(26): Disable final clamp for bicubic filtering */
\t{ REG_A6XX_TPL1_DBG_ECO_CNTL1, 0x04000720, BIT(PIPE_NONE) },
\t{ REG_A6XX_UCHE_MODE_CNTL, 0x80080000, BIT(PIPE_NONE) },
\t{ REG_A8XX_UCHE_CCHE_MODE_CNTL, 0x00001000, BIT(PIPE_NONE) },
\t{ REG_A8XX_UCHE_CCHE_CACHE_WAYS, 0x00000800, BIT(PIPE_NONE) },
\t{ REG_A8XX_UCHE_GBIF_GX_CONFIG, 0x010240e0, BIT(PIPE_NONE) },
\t{ REG_A8XX_UCHE_VARB_IDLE_TIMEOUT, 0x00000020, BIT(PIPE_NONE) },
\t{ REG_A7XX_VFD_DBG_ECO_CNTL, 0x00008000, BIT(PIPE_BV) | BIT(PIPE_BR) },
\t{ REG_A8XX_VFD_CB_BV_THRESHOLD, 0x00500050, BIT(PIPE_BV) | BIT(PIPE_BR) },
\t{ REG_A8XX_VFD_CB_BR_THRESHOLD, 0x00600060, BIT(PIPE_BV) | BIT(PIPE_BR) },
\t{ REG_A8XX_VFD_CB_BUSY_REQ_CNT, 0x00200020, BIT(PIPE_BV) | BIT(PIPE_BR) },
\t{ REG_A8XX_VFD_CB_LP_REQ_CNT, 0x00000020, BIT(PIPE_BV) | BIT(PIPE_BR) },
\t{ REG_A8XX_VPC_FLATSHADE_MODE_CNTL, 0x00000001, BIT(PIPE_BV) | BIT(PIPE_BR) },
\t{ },
};

static const u32 a840_protect_regs[] = {"""

replace_once(CAT_C, OLD_CAT_REGS, NEW_CAT_REGS, "a6xx_catalog.c a829_nonctxt_regs")

OLD_CAT_GPU = """\t\t.speedbins = ADRENO_SPEEDBINS(
\t\t\t{ 0,   0 },
\t\t\t{ 273, 1 },
\t\t\t{ 252, 2 },
\t\t\t{ 221, 3 },
\t\t),
\t}, {
\t\t.chip_ids = ADRENO_CHIP_IDS(0x44010000),"""

NEW_CAT_GPU = """\t\t.speedbins = ADRENO_SPEEDBINS(
\t\t\t{ 0,   0 },
\t\t\t{ 273, 1 },
\t\t\t{ 252, 2 },
\t\t\t{ 221, 3 },
\t\t),
\t}, {
\t\t.chip_ids = ADRENO_CHIP_IDS(0x44030a20),
\t\t.revn = 829,
\t\t.family = ADRENO_8XX_GEN2,
\t\t.fw = {
\t\t\t[ADRENO_FW_SQE] = "gen80900_sqe.fw",
\t\t\t[ADRENO_FW_GMU] = "gen80900_gmu.bin",
\t\t\t[ADRENO_FW_AQE] = "gen80900_aqe.fw",
\t\t},
\t\t.gmem = 2432 * SZ_1K,
\t\t.inactive_period = DRM_MSM_INACTIVE_PERIOD,
\t\t.quirks = ADRENO_QUIRK_HAS_CACHED_COHERENT |
\t\t\t  ADRENO_QUIRK_HAS_HW_APRIV |
\t\t\t  ADRENO_QUIRK_PREEMPTION |
\t\t\t  ADRENO_QUIRK_IFPC,
\t\t.funcs = &a8xx_gpu_funcs,
\t\t.a6xx = &(const struct a6xx_info) {
\t\t\t.protect = &a840_protect,
\t\t\t.nonctxt_reglist = a829_nonctxt_regs,
\t\t\t.pwrup_reglist = &a840_pwrup_reglist,
\t\t\t.dyn_pwrup_reglist = &a840_dyn_pwrup_reglist,
\t\t\t.ifpc_reglist = &a840_ifpc_reglist,
\t\t\t.gbif_cx = a840_gbif,
\t\t\t.max_slices = 2,
\t\t\t.gmu_chipid = 0x8090000,
\t\t\t.bcms = (const struct a6xx_bcm[]) {
\t\t\t\t{ .name = "SH0", .buswidth = 16 },
\t\t\t\t{ .name = "MC0", .buswidth = 4 },
\t\t\t\t{
\t\t\t\t\t.name = "ACV",
\t\t\t\t\t.fixed = true,
\t\t\t\t\t.perfmode = BIT(2),
\t\t\t\t\t.perfmode_bw = 10687500,
\t\t\t\t},
\t\t\t\t{ /* sentinel */ },
\t\t\t},
\t\t},
\t\t.preempt_record_size = 3708 * SZ_1K,
\t}, {
\t\t.chip_ids = ADRENO_CHIP_IDS(0x44010000),"""

replace_once(CAT_C, OLD_CAT_GPU, NEW_CAT_GPU, "a6xx_catalog.c Adreno 829 entry")

# 5d. Add Alor / Molokai UBWC config and SM8845 SoC ID
OLD_UBWC = """\t{ .compatible = "qcom,kaanapali", .data = &ubwc_6_0_hbb16 },"""

NEW_UBWC = """\t{ .compatible = "qcom,alor", .data = &ubwc_6_0_hbb16 },
\t{ .compatible = "qcom,kaanapali", .data = &ubwc_6_0_hbb16 },
\t{ .compatible = "qcom,molokai", .data = &ubwc_6_0_hbb16 },"""

replace_once(UBWC_C, OLD_UBWC, NEW_UBWC, "ubwc_config.c Alor/Molokai UBWC 6.0")

OLD_IDS = """#define QCOM_ID_QCS615\t\t\t680"""

NEW_IDS = """#define QCOM_ID_QCS615\t\t\t680
#define QCOM_ID_SM8845\t\t\t685"""

replace_once(IDS_H, OLD_IDS, NEW_IDS, "qcom,ids.h QCOM_ID_SM8845")

OLD_SOCINFO = """\t{ qcom_board_id(QCS615) },"""

NEW_SOCINFO = """\t{ qcom_board_id(QCS615) },
\t{ qcom_board_id(SM8845) },"""

replace_once(SOCINFO_C, OLD_SOCINFO, NEW_SOCINFO, "socinfo.c SM8845")

# 5e. Guard rpmhpd against Molokai zero-level gmxc.lvl underflow and prevent
#     rpmhpd_sync_state() from dropping bootloader CX/MX/EBI/MMCX rails when
#     gxclkctl (currently the sole DT consumer of &rpmhpd) finishes probing.
OLD_RPMHPD_AGG = """\tif (pd->state_synced) {
\t\tto_active_sleep(pd, corner, &this_active_corner, &this_sleep_corner);"""

NEW_RPMHPD_AGG = """\tif (!pd->level_count)
\t\treturn 0;

\tif (pd->state_synced) {
\t\tto_active_sleep(pd, corner, &this_active_corner, &this_sleep_corner);"""

replace_once(RPMHPD_C, OLD_RPMHPD_AGG, NEW_RPMHPD_AGG, "rpmhpd.c guard zero-level aggregate")

OLD_RPMHPD_PERF = """\tguard(mutex)(&rpmhpd_lock);

\tfor (i = 0; i < pd->level_count; i++)"""

NEW_RPMHPD_PERF = """\tguard(mutex)(&rpmhpd_lock);

\tif (!pd->level_count)
\t\treturn 0;

\tfor (i = 0; i < pd->level_count; i++)"""

replace_once(RPMHPD_C, OLD_RPMHPD_PERF, NEW_RPMHPD_PERF, "rpmhpd.c guard zero-level perf")

OLD_RPMHPD_SYNC = """static void rpmhpd_sync_state(struct device *dev)
{
\tconst struct rpmhpd_desc *desc = of_device_get_match_data(dev);
\tstruct rpmhpd **rpmhpds = desc->rpmhpds;
\tunsigned int corner;
\tstruct rpmhpd *pd;
\tunsigned int i;
\tint ret;

\tof_genpd_sync_state(dev->of_node);

\tmutex_lock(&rpmhpd_lock);
\tfor (i = 0; i < desc->num_pds; i++) {
\t\tpd = rpmhpds[i];
\t\tif (!pd)
\t\t\tcontinue;

\t\tpd->state_synced = true;
\t\tif (pd->enabled)
\t\t\tcorner = max(pd->corner, pd->enable_corner);
\t\telse
\t\t\tcorner = 0;

\t\tret = rpmhpd_aggregate_corner(pd, corner);
\t\tif (ret)
\t\t\tdev_err(dev, "failed to sync %s\\n", pd->res_name);
\t}
\tmutex_unlock(&rpmhpd_lock);
}"""

NEW_RPMHPD_SYNC = """static void rpmhpd_sync_state(struct device *dev)
{
\tdev_info(dev, "skipping rpmhpd sync_state to preserve bootloader rails\\n");
}"""

replace_once(RPMHPD_C, OLD_RPMHPD_SYNC, NEW_RPMHPD_SYNC, "rpmhpd.c preserve bootloader rails on sync_state")

# 5z. Fix Linux 7.3 strict pinmux: mark gpio & egpio as GPIO pinfunctions in pinctrl-alor.c
replace_once(
    PINCTRL_C,
    "\tMSM_PIN_FUNCTION(gpio),",
    "\tMSM_GPIO_PIN_FUNCTION(gpio),",
    "pinctrl-alor.c mark gpio as MSM_GPIO_PIN_FUNCTION",
)
replace_once(
    PINCTRL_C,
    "\tMSM_PIN_FUNCTION(egpio),",
    "\tMSM_GPIO_PIN_FUNCTION(egpio),",
    "pinctrl-alor.c mark egpio as MSM_GPIO_PIN_FUNCTION",
)

# 5aa. Add hardware-IRQ-synced GT9916K 17x38 Mutual + Self-Cap THP solver to goodix_berlin_core.c
replace_once(
    GOODIX_C,
    "#include <linux/unaligned.h>",
    """#include <linux/ktime.h>
#include <linux/math.h>
#include <linux/math64.h>
#include <linux/unaligned.h>""",
    "goodix_berlin_core.c add ktime/math headers for THP",
)

OLD_GOODIX_STRUCT = """\t/* Runtime parameters extracted from IC_INFO buffer  */
\tu32 touch_data_addr;
\tu32 cmd_addr;"""

NEW_GOODIX_STRUCT = """\t/* Runtime parameters extracted from IC_INFO buffer  */
\tu32 touch_data_addr;
\tu32 cmd_addr;
\tu32 frame_data_addr;
\tu8 drv_num;
\tu8 sen_num;

\t/* Pure-THP hardware-IRQ-synced 17x38 mutual + self-cap solver (GT9916K) */
\tbool thp_mode;
\tbool thp_calibrated;
\tu8 thp_cal_skip;
\tu8 thp_cal_count;
\tu8 thp_bad_frames;
\tu8 thp_shift_frames;
\tu16 thp_last_fc;
\tu16 thp_quiet_frames;
\tu8 *thp_raw_buf;
\ts16 *thp_diff;
\ts32 *thp_base_mut;
\ts32 *thp_base_tx;
\ts32 *thp_base_rx;
\ts16 *thp_cal_mut;
\ts16 *thp_cal_tx;
\ts16 *thp_cal_rx;
\tstruct {
\t\tint v, r, c;
\t} thp_peaks[32];
\tstruct {
\t\tbool active;
\t\tint x, y, maj;
\t\tint down_x, down_y;
\t\tint peak_v, max_peak;
\t\tbool dragging;
\t\tu8 miss;
\t} thp_slots[5];
\tstruct {
\t\tint x, y;
\t} thp_cands[5];
\tint thp_cand_cnt;
\tstruct {
\t\tktime_t ts;
\t\tint x, y;
\t} thp_recent_ups[5];
\tint thp_up_cnt;"""

replace_once(GOODIX_C, OLD_GOODIX_STRUCT, NEW_GOODIX_STRUCT, "goodix_berlin_core.c add THP state to struct goodix_berlin_core")

OLD_GOODIX_PARSE = """\t/* IC_INFO Parameters, variable width structure */
\toffset += 4 * sizeof(u8); /* drv_num, sen_num, button_num, force_num */
\tif (offset >= length)
\t\tgoto invalid_offset;"""

NEW_GOODIX_PARSE = """\t/* IC_INFO Parameters, variable width structure */
\tif (offset + 4 >= length)
\t\tgoto invalid_offset;
\tcd->drv_num = data[offset];
\tcd->sen_num = data[offset + 1];
\toffset += 4 * sizeof(u8); /* drv_num, sen_num, button_num, force_num */"""

replace_once(GOODIX_C, OLD_GOODIX_PARSE, NEW_GOODIX_PARSE, "goodix_berlin_core.c capture drv_num and sen_num")

OLD_GOODIX_MISC = """\tcd->touch_data_addr = le32_to_cpu(misc->touch_data_addr);
\tcd->cmd_addr = le32_to_cpu(misc->cmd_addr);"""

NEW_GOODIX_MISC = """\tcd->touch_data_addr = le32_to_cpu(misc->touch_data_addr);
\tcd->cmd_addr = le32_to_cpu(misc->cmd_addr);
\tcd->frame_data_addr = le32_to_cpu(misc->frame_data_addr);"""

replace_once(GOODIX_C, OLD_GOODIX_MISC, NEW_GOODIX_MISC, "goodix_berlin_core.c capture frame_data_addr")

OLD_GOODIX_IRQ = """static irqreturn_t goodix_berlin_irq(int irq, void *data)
{
\tstruct goodix_berlin_core *cd = data;
\tint error;"""

NEW_GOODIX_IRQ = """#define GOODIX_THP_DRV\t\t17
#define GOODIX_THP_SEN\t\t38
#define GOODIX_THP_MUT_N\t(GOODIX_THP_DRV * GOODIX_THP_SEN)
#define GOODIX_THP_MUT_W0\t10
#define GOODIX_THP_TX_W0\t659
#define GOODIX_THP_RX_W0\t676
#define GOODIX_THP_READ_WORDS\t(GOODIX_THP_RX_W0 + GOODIX_THP_SEN)
#define GOODIX_THP_READ_BYTES\t(GOODIX_THP_READ_WORDS * 2)
#define GOODIX_THP_FRAME_LEN\t1872
#define GOODIX_THP_CAL_SKIP\t16
#define GOODIX_THP_CAL_FRAMES\t11
#define GOODIX_THP_MAX_SLOTS\t5
#define GOODIX_THP_WEIGHT_FLOOR\t16
#define GOODIX_THP_TAP_LOCK_SQ\t(42 * 42)
#define GOODIX_THP_MISS_REL\t2
#define GOODIX_THP_REBOUND_NS\t(60LL * NSEC_PER_MSEC)
#define GOODIX_THP_REBOUND_SQ\t(160 * 160)

static void goodix_thp_sort_s16(s16 *arr, int n)
{
\tint i, j;

\tfor (i = 1; i < n; i++) {
\t\ts16 key = arr[i];

\t\tfor (j = i - 1; j >= 0 && arr[j] > key; j--)
\t\t\tarr[j + 1] = arr[j];
\t\tarr[j + 1] = key;
\t}
}

static void goodix_thp_reset_state(struct goodix_berlin_core *cd)
{
\tmemset(cd->thp_slots, 0, sizeof(cd->thp_slots));
\tcd->thp_cand_cnt = 0;
\tcd->thp_up_cnt = 0;
}

static void goodix_thp_release_all(struct goodix_berlin_core *cd)
{
\tgoodix_thp_reset_state(cd);
\tif (cd->input_dev) {
\t\tinput_mt_sync_frame(cd->input_dev);
\t\tinput_sync(cd->input_dev);
\t}
}

static void goodix_thp_recal(struct goodix_berlin_core *cd)
{
\tgoodix_thp_release_all(cd);
\tcd->thp_calibrated = false;
\tcd->thp_cal_skip = 0;
\tcd->thp_cal_count = 0;
\tcd->thp_bad_frames = 0;
\tcd->thp_shift_frames = 0;
\tcd->thp_last_fc = 0xffff;
\tcd->thp_quiet_frames = 0;
}

static int goodix_berlin_thp_init(struct goodix_berlin_core *cd)
{
\tif (cd->drv_num != GOODIX_THP_DRV || cd->sen_num != GOODIX_THP_SEN ||
\t    cd->frame_data_addr < 0x10000 ||
\t    memcmp(cd->fw_version.patch_pid, "9916K", 5))
\t\treturn 0;

\tcd->thp_raw_buf = devm_kzalloc(cd->dev, GOODIX_THP_READ_BYTES, GFP_KERNEL);
\tcd->thp_diff = devm_kcalloc(cd->dev, GOODIX_THP_MUT_N, sizeof(s16), GFP_KERNEL);
\tcd->thp_base_mut = devm_kcalloc(cd->dev, GOODIX_THP_MUT_N, sizeof(s32), GFP_KERNEL);
\tcd->thp_base_tx = devm_kcalloc(cd->dev, GOODIX_THP_DRV, sizeof(s32), GFP_KERNEL);
\tcd->thp_base_rx = devm_kcalloc(cd->dev, GOODIX_THP_SEN, sizeof(s32), GFP_KERNEL);
\tcd->thp_cal_mut = devm_kcalloc(cd->dev, GOODIX_THP_CAL_FRAMES * GOODIX_THP_MUT_N,
\t\t\t\t       sizeof(s16), GFP_KERNEL);
\tcd->thp_cal_tx = devm_kcalloc(cd->dev, GOODIX_THP_CAL_FRAMES * GOODIX_THP_DRV,
\t\t\t\t      sizeof(s16), GFP_KERNEL);
\tcd->thp_cal_rx = devm_kcalloc(cd->dev, GOODIX_THP_CAL_FRAMES * GOODIX_THP_SEN,
\t\t\t\t      sizeof(s16), GFP_KERNEL);
\tif (!cd->thp_raw_buf || !cd->thp_diff || !cd->thp_base_mut ||
\t    !cd->thp_base_tx || !cd->thp_base_rx || !cd->thp_cal_mut ||
\t    !cd->thp_cal_tx || !cd->thp_cal_rx)
\t\treturn -ENOMEM;

\tcd->thp_mode = true;
\tgoodix_thp_recal(cd);
\tdev_info(cd->dev, "GT9916K pure-THP IRQ mode enabled (frame=0x%x, %ux%u)\\n",
\t\t cd->frame_data_addr, cd->drv_num, cd->sen_num);
\treturn 0;
}

static void goodix_berlin_thp_irq(struct goodix_berlin_core *cd)
{
\tstruct {
\t\tint px, py, maj, peak_v, pr, pc;
\t} pts[GOODIX_THP_MAX_SLOTS];
\tstruct {
\t\tint x, y;
\t} next_cands[GOODIX_THP_MAX_SLOTS];
\tint tx_rise[GOODIX_THP_DRV];
\tint rx_rise[GOODIX_THP_SEN];
\tbool used_pts[GOODIX_THP_MAX_SLOTS] = {};
\tu8 *buf = cd->thp_raw_buf;
\tu16 fc, flen;
\tint i, r, c, nr, nc, k, si, j;
\tint max_d = -32768, neg_cells = 0, pos_cells = 0;
\tint active_cnt = 0, peak_cnt = 0, pt_cnt = 0, next_cand_cnt = 0;
\tint th_scan, max_x, max_y;
\tktime_t now;
\tint error;

\terror = regmap_raw_read(cd->regmap, cd->frame_data_addr, buf,
\t\t\t\tGOODIX_THP_READ_BYTES);
\tif (error)
\t\treturn;

\tfc = get_unaligned_le16(&buf[4]);
\tflen = get_unaligned_le16(&buf[6]);
\tif (flen != GOODIX_THP_FRAME_LEN) {
\t\tif (cd->thp_bad_frames < 40) {
\t\t\tcd->thp_bad_frames++;
\t\t} else {
\t\t\tdev_warn_ratelimited(cd->dev,
\t\t\t\t\t     "GT9916K THP bad frame len=%u, resetting IC\\n",
\t\t\t\t\t     flen);
\t\t\tgoodix_thp_recal(cd);
\t\t\tif (cd->reset_gpio)
\t\t\t\tgoodix_berlin_request_handle_reset(cd);
\t\t}
\t\treturn;
\t}
\tcd->thp_bad_frames = 0;
\tif (fc == cd->thp_last_fc)
\t\treturn;
\tcd->thp_last_fc = fc;

\t/* Robust startup baseline calibration (skip 16 settling frames, sample 11) */
\tif (!cd->thp_calibrated) {
\t\tif (cd->thp_cal_skip < GOODIX_THP_CAL_SKIP) {
\t\t\tcd->thp_cal_skip++;
\t\t\treturn;
\t\t}
\t\tk = cd->thp_cal_count;
\t\tfor (i = 0; i < GOODIX_THP_MUT_N; i++)
\t\t\tcd->thp_cal_mut[i * GOODIX_THP_CAL_FRAMES + k] =
\t\t\t\t(s16)get_unaligned_le16(&buf[(GOODIX_THP_MUT_W0 + i) * 2]);
\t\tfor (i = 0; i < GOODIX_THP_DRV; i++)
\t\t\tcd->thp_cal_tx[i * GOODIX_THP_CAL_FRAMES + k] =
\t\t\t\t(s16)get_unaligned_le16(&buf[(GOODIX_THP_TX_W0 + i) * 2]);
\t\tfor (i = 0; i < GOODIX_THP_SEN; i++)
\t\t\tcd->thp_cal_rx[i * GOODIX_THP_CAL_FRAMES + k] =
\t\t\t\t(s16)get_unaligned_le16(&buf[(GOODIX_THP_RX_W0 + i) * 2]);
\t\tcd->thp_cal_count++;
\t\tif (cd->thp_cal_count < GOODIX_THP_CAL_FRAMES)
\t\t\treturn;

\t\tfor (i = 0; i < GOODIX_THP_MUT_N; i++) {
\t\t\ts16 *col = &cd->thp_cal_mut[i * GOODIX_THP_CAL_FRAMES];

\t\t\tgoodix_thp_sort_s16(col, GOODIX_THP_CAL_FRAMES);
\t\t\tcd->thp_base_mut[i] = (s32)col[7] << 8;
\t\t}
\t\tfor (i = 0; i < GOODIX_THP_DRV; i++) {
\t\t\ts16 *col = &cd->thp_cal_tx[i * GOODIX_THP_CAL_FRAMES];

\t\t\tgoodix_thp_sort_s16(col, GOODIX_THP_CAL_FRAMES);
\t\t\tcd->thp_base_tx[i] = (s32)col[3] << 8;
\t\t}
\t\tfor (i = 0; i < GOODIX_THP_SEN; i++) {
\t\t\ts16 *col = &cd->thp_cal_rx[i * GOODIX_THP_CAL_FRAMES];

\t\t\tgoodix_thp_sort_s16(col, GOODIX_THP_CAL_FRAMES);
\t\t\tcd->thp_base_rx[i] = (s32)col[3] << 8;
\t\t}
\t\tcd->thp_calibrated = true;
\t\tcd->thp_quiet_frames = 0;
\t\tcd->thp_shift_frames = 0;
\t\tdev_info(cd->dev, "GT9916K THP baseline calibrated\\n");
\t\treturn;
\t}

\tfor (i = 0; i < GOODIX_THP_MUT_N; i++) {
\t\ts16 cur = (s16)get_unaligned_le16(&buf[(GOODIX_THP_MUT_W0 + i) * 2]);
\t\tint d = (cd->thp_base_mut[i] >> 8) - cur;

\t\tcd->thp_diff[i] = (s16)clamp_t(int, d, -32768, 32767);
\t\tif (d > max_d)
\t\t\tmax_d = d;
\t\tif (d < -25)
\t\t\tneg_cells++;
\t\telse if (d > 25)
\t\t\tpos_cells++;
\t}
\tif (neg_cells > 320 || pos_cells > 320) {
\t\tif (++cd->thp_shift_frames >= 8) {
\t\t\tdev_info_ratelimited(cd->dev,
\t\t\t\t\t     "GT9916K THP global shift (neg=%d pos=%d), recalibrating\\n",
\t\t\t\t\t     neg_cells, pos_cells);
\t\t\tgoodix_thp_recal(cd);
\t\t\treturn;
\t\t}
\t} else {
\t\tcd->thp_shift_frames = 0;
\t}
\tfor (i = 0; i < GOODIX_THP_DRV; i++) {
\t\ts16 cur = (s16)get_unaligned_le16(&buf[(GOODIX_THP_TX_W0 + i) * 2]);

\t\ttx_rise[i] = cur - (cd->thp_base_tx[i] >> 8);
\t}
\tfor (i = 0; i < GOODIX_THP_SEN; i++) {
\t\ts16 cur = (s16)get_unaligned_le16(&buf[(GOODIX_THP_RX_W0 + i) * 2]);

\t\trx_rise[i] = cur - (cd->thp_base_rx[i] >> 8);
\t}

\tfor (si = 0; si < GOODIX_THP_MAX_SLOTS; si++)
\t\tif (cd->thp_slots[si].active)
\t\t\tactive_cnt++;

\tth_scan = active_cnt ? 35 : 42;
\tmax_x = cd->props.max_x ? cd->props.max_x : 1439;
\tmax_y = cd->props.max_y ? cd->props.max_y : 3167;

\tif (max_d >= th_scan) {
\t\tfor (r = 0; r < GOODIX_THP_DRV; r++) {
\t\t\tint r0 = r ? r - 1 : 0;
\t\t\tint r1 = (r == GOODIX_THP_DRV - 1) ? r : r + 1;

\t\t\tfor (c = 0; c < GOODIX_THP_SEN; c++) {
\t\t\t\tint v = cd->thp_diff[r * GOODIX_THP_SEN + c];
\t\t\t\tint c0, c1;
\t\t\t\tbool is_max = true;

\t\t\t\tif (v < th_scan)
\t\t\t\t\tcontinue;
\t\t\t\tc0 = c ? c - 1 : 0;
\t\t\t\tc1 = (c == GOODIX_THP_SEN - 1) ? c : c + 1;
\t\t\t\tfor (nr = r0; nr <= r1 && is_max; nr++) {
\t\t\t\t\tfor (nc = c0; nc <= c1; nc++) {
\t\t\t\t\t\tint nv;

\t\t\t\t\t\tif (nr == r && nc == c)
\t\t\t\t\t\t\tcontinue;
\t\t\t\t\t\tnv = cd->thp_diff[nr * GOODIX_THP_SEN + nc];
\t\t\t\t\t\tif (nv > v || (nv == v && (nr < r || (nr == r && nc < c)))) {
\t\t\t\t\t\t\tis_max = false;
\t\t\t\t\t\t\tbreak;
\t\t\t\t\t\t}
\t\t\t\t\t}
\t\t\t\t}
\t\t\t\tif (!is_max)
\t\t\t\t\tcontinue;
\t\t\t\tif (peak_cnt < 32) {
\t\t\t\t\tcd->thp_peaks[peak_cnt].v = v;
\t\t\t\t\tcd->thp_peaks[peak_cnt].r = r;
\t\t\t\t\tcd->thp_peaks[peak_cnt].c = c;
\t\t\t\t\tpeak_cnt++;
\t\t\t\t} else {
\t\t\t\t\tint min_k = 0;

\t\t\t\t\tfor (k = 1; k < 32; k++)
\t\t\t\t\t\tif (cd->thp_peaks[k].v < cd->thp_peaks[min_k].v)
\t\t\t\t\t\t\tmin_k = k;
\t\t\t\t\tif (v > cd->thp_peaks[min_k].v) {
\t\t\t\t\t\tcd->thp_peaks[min_k].v = v;
\t\t\t\t\t\tcd->thp_peaks[min_k].r = r;
\t\t\t\t\t\tcd->thp_peaks[min_k].c = c;
\t\t\t\t\t}
\t\t\t\t}
\t\t\t}
\t\t}

\t\t/* Sort peaks descending */
\t\tfor (i = 0; i < peak_cnt - 1; i++) {
\t\t\tfor (j = i + 1; j < peak_cnt; j++) {
\t\t\t\tif (cd->thp_peaks[j].v > cd->thp_peaks[i].v)
\t\t\t\t\tswap(cd->thp_peaks[i], cd->thp_peaks[j]);
\t\t\t}
\t\t}

\t\tfor (k = 0; k < peak_cnt && pt_cnt < GOODIX_THP_MAX_SLOTS; k++) {
\t\t\tint v = cd->thp_peaks[k].v;
\t\t\tint pr = cd->thp_peaks[k].r;
\t\t\tint pc = cd->thp_peaks[k].c;
\t\t\ts64 sum9 = 0, wsum = 0, rsum = 0, csum = 0;
\t\t\tint px, py, cells = 0, tx_loc = -32768, rx_loc = -32768;
\t\t\tbool merged = false, near_active = false, ok = false;
\t\t\tbool is_edge = (pr == 0 || pr == GOODIX_THP_DRV - 1 ||
\t\t\t\t\tpc == 0 || pc >= GOODIX_THP_SEN - 2);

\t\t\tfor (j = 0; j < pt_cnt; j++) {
\t\t\t\tif (abs(pr - pts[j].pr) <= 2 && abs(pc - pts[j].pc) <= 2) {
\t\t\t\t\tmerged = true;
\t\t\t\t\tbreak;
\t\t\t\t}
\t\t\t}
\t\t\tif (merged)
\t\t\t\tcontinue;

\t\t\tfor (nr = max(0, pr - 1); nr <= min(GOODIX_THP_DRV - 1, pr + 1); nr++) {
\t\t\t\tfor (nc = max(0, pc - 1); nc <= min(GOODIX_THP_SEN - 1, pc + 1); nc++) {
\t\t\t\t\tint dv = cd->thp_diff[nr * GOODIX_THP_SEN + nc];

\t\t\t\t\tcells++;
\t\t\t\t\tif (dv > 0)
\t\t\t\t\t\tsum9 += dv;
\t\t\t\t\tif (dv > GOODIX_THP_WEIGHT_FLOOR) {
\t\t\t\t\t\tu32 d0 = (u32)(dv - GOODIX_THP_WEIGHT_FLOOR);
\t\t\t\t\t\ts64 w = (s64)d0 * (s64)int_sqrt(d0 << 4);

\t\t\t\t\t\twsum += w;
\t\t\t\t\t\trsum += (s64)nr * w;
\t\t\t\t\t\tcsum += (s64)nc * w;
\t\t\t\t\t}
\t\t\t\t}
\t\t\t}
\t\t\tif (wsum <= 0)
\t\t\t\tcontinue;
\t\t\tif (cells > 0 && cells < 9)
\t\t\t\tsum9 = sum9 * 9 / cells;

\t\t\tpx = (int)div64_s64(2 * rsum * max_x + (s64)(GOODIX_THP_DRV - 1) * wsum,
\t\t\t\t\t    2LL * (GOODIX_THP_DRV - 1) * wsum);
\t\t\tpy = (int)div64_s64(2 * csum * max_y + (s64)(GOODIX_THP_SEN - 1) * wsum,
\t\t\t\t\t    2LL * (GOODIX_THP_SEN - 1) * wsum);
\t\t\tpx = clamp_t(int, px, 0, max_x);
\t\t\tpy = clamp_t(int, py, 0, max_y);

\t\t\tfor (nr = max(0, pr - 2); nr <= min(GOODIX_THP_DRV - 1, pr + 2); nr++)
\t\t\t\tif (tx_rise[nr] > tx_loc)
\t\t\t\t\ttx_loc = tx_rise[nr];
\t\t\tfor (nc = max(0, pc - 2); nc <= min(GOODIX_THP_SEN - 1, pc + 2); nc++)
\t\t\t\tif (rx_rise[nc] > rx_loc)
\t\t\t\t\trx_loc = rx_rise[nc];

\t\t\tfor (si = 0; si < GOODIX_THP_MAX_SLOTS; si++) {
\t\t\t\ts64 dx, dy;

\t\t\t\tif (!cd->thp_slots[si].active)
\t\t\t\t\tcontinue;
\t\t\t\tdx = px - cd->thp_slots[si].x;
\t\t\t\tdy = py - cd->thp_slots[si].y;
\t\t\t\tif (dx * dx + dy * dy < 110LL * 110LL) {
\t\t\t\t\tnear_active = true;
\t\t\t\t\tbreak;
\t\t\t\t}
\t\t\t}

\t\t\tif (near_active) {
\t\t\t\tok = (v >= 55 && sum9 >= 130 && (tx_loc >= 25 || rx_loc >= 25)) ||
\t\t\t\t     (is_edge && v >= 36 && sum9 >= 85 && (tx_loc >= 12 || rx_loc >= 12)) ||
\t\t\t\t     (v >= 140 && sum9 >= 320 && (tx_loc >= 18 || rx_loc >= 18));
\t\t\t} else {
\t\t\t\tbool strong_new = v >= 180 && sum9 >= 450 &&
\t\t\t\t\t\t  tx_loc >= 45 && rx_loc >= 35;
\t\t\t\tbool normal_new = (v >= 65 && sum9 >= 160 &&
\t\t\t\t\t\t   tx_loc >= 32 && rx_loc >= 24 &&
\t\t\t\t\t\t   (tx_loc + rx_loc) >= 65) ||
\t\t\t\t\t\t  (is_edge && v >= 38 && sum9 >= 100 &&
\t\t\t\t\t\t   tx_loc >= 14 && rx_loc >= 12 &&
\t\t\t\t\t\t   (tx_loc + rx_loc) >= 32);

\t\t\t\tif (strong_new) {
\t\t\t\t\tok = true;
\t\t\t\t} else if (normal_new) {
\t\t\t\t\tif (next_cand_cnt < GOODIX_THP_MAX_SLOTS) {
\t\t\t\t\t\tnext_cands[next_cand_cnt].x = px;
\t\t\t\t\t\tnext_cands[next_cand_cnt].y = py;
\t\t\t\t\t\tnext_cand_cnt++;
\t\t\t\t\t}
\t\t\t\t\tfor (j = 0; j < cd->thp_cand_cnt; j++) {
\t\t\t\t\t\ts64 dx = px - cd->thp_cands[j].x;
\t\t\t\t\t\ts64 dy = py - cd->thp_cands[j].y;

\t\t\t\t\t\tif (dx * dx + dy * dy < 120LL * 120LL) {
\t\t\t\t\t\t\tok = true;
\t\t\t\t\t\t\tbreak;
\t\t\t\t\t\t}
\t\t\t\t\t}
\t\t\t\t}
\t\t\t}

\t\t\tif (!ok)
\t\t\t\tcontinue;

\t\t\tpts[pt_cnt].px = px;
\t\t\tpts[pt_cnt].py = py;
\t\t\tpts[pt_cnt].maj = clamp_t(int, v / 3, 10, 255);
\t\t\tpts[pt_cnt].peak_v = v;
\t\t\tpts[pt_cnt].pr = pr;
\t\t\tpts[pt_cnt].pc = pc;
\t\t\tpt_cnt++;
\t\t}
\t}

\tcd->thp_cand_cnt = next_cand_cnt;
\tfor (i = 0; i < next_cand_cnt; i++) {
\t\tcd->thp_cands[i].x = next_cands[i].x;
\t\tcd->thp_cands[i].y = next_cands[i].y;
\t}

\t/*
\t * Per-cell baseline drift tracking when no touches are active:
\t * - Large negative drift (d < -12) is never a finger -> recover fast (>> 4)
\t * - Normal idle noise (-12..34) -> symmetric gentle tracking (>> 7)
\t * - Localized positive drift stuck with zero touches for >=45 frames -> melt (>> 6)
\t */
\tif (!pt_cnt && !active_cnt) {
\t\tif (cd->thp_quiet_frames < 1000)
\t\t\tcd->thp_quiet_frames++;
\t\tfor (i = 0; i < GOODIX_THP_MUT_N; i++) {
\t\t\ts16 cur = (s16)get_unaligned_le16(&buf[(GOODIX_THP_MUT_W0 + i) * 2]);
\t\t\tint d = cd->thp_diff[i];
\t\t\ts32 delta = ((s32)cur << 8) - cd->thp_base_mut[i];

\t\t\tif (d < -12)
\t\t\t\tcd->thp_base_mut[i] += delta >> 4;
\t\t\telse if (d < 35)
\t\t\t\tcd->thp_base_mut[i] += delta >> 7;
\t\t\telse if (cd->thp_quiet_frames >= 45)
\t\t\t\tcd->thp_base_mut[i] += delta >> 6;
\t\t}
\t\tfor (i = 0; i < GOODIX_THP_DRV; i++) {
\t\t\ts16 cur = (s16)get_unaligned_le16(&buf[(GOODIX_THP_TX_W0 + i) * 2]);
\t\t\tint v = tx_rise[i];
\t\t\ts32 delta = ((s32)cur << 8) - cd->thp_base_tx[i];

\t\t\tif (v < -12)
\t\t\t\tcd->thp_base_tx[i] += delta >> 4;
\t\t\telse if (v < 35)
\t\t\t\tcd->thp_base_tx[i] += delta >> 7;
\t\t\telse if (cd->thp_quiet_frames >= 45)
\t\t\t\tcd->thp_base_tx[i] += delta >> 6;
\t\t}
\t\tfor (i = 0; i < GOODIX_THP_SEN; i++) {
\t\t\ts16 cur = (s16)get_unaligned_le16(&buf[(GOODIX_THP_RX_W0 + i) * 2]);
\t\t\tint v = rx_rise[i];
\t\t\ts32 delta = ((s32)cur << 8) - cd->thp_base_rx[i];

\t\t\tif (v < -12)
\t\t\t\tcd->thp_base_rx[i] += delta >> 4;
\t\t\telse if (v < 35)
\t\t\t\tcd->thp_base_rx[i] += delta >> 7;
\t\t\telse if (cd->thp_quiet_frames >= 45)
\t\t\t\tcd->thp_base_rx[i] += delta >> 6;
\t\t}
\t} else {
\t\tcd->thp_quiet_frames = 0;
\t}

\tnow = ktime_get();
\t/* Prune expired post-lift rebound entries */
\tk = 0;
\tfor (i = 0; i < cd->thp_up_cnt; i++) {
\t\tif (ktime_to_ns(ktime_sub(now, cd->thp_recent_ups[i].ts)) < GOODIX_THP_REBOUND_NS)
\t\t\tcd->thp_recent_ups[k++] = cd->thp_recent_ups[i];
\t}
\tcd->thp_up_cnt = k;

\t/* Update existing slots */
\tfor (si = 0; si < GOODIX_THP_MAX_SLOTS; si++) {
\t\tint best_j = -1;
\t\ts64 best_dsq;

\t\tif (!cd->thp_slots[si].active)
\t\t\tcontinue;
\t\tif (cd->thp_slots[si].miss > 0)
\t\t\tbest_dsq = 80LL * 80LL;
\t\telse if (!cd->thp_slots[si].dragging)
\t\t\tbest_dsq = 120LL * 120LL;
\t\telse
\t\t\tbest_dsq = 220LL * 220LL;

\t\tfor (j = 0; j < pt_cnt; j++) {
\t\t\ts64 dx, dy, dsq;

\t\t\tif (used_pts[j])
\t\t\t\tcontinue;
\t\t\tdx = pts[j].px - cd->thp_slots[si].x;
\t\t\tdy = pts[j].py - cd->thp_slots[si].y;
\t\t\tdsq = dx * dx + dy * dy;
\t\t\tif (dsq < best_dsq) {
\t\t\t\tbest_dsq = dsq;
\t\t\t\tbest_j = j;
\t\t\t}
\t\t}
\t\tif (best_j >= 0) {
\t\t\tint px = pts[best_j].px;
\t\t\tint py = pts[best_j].py;
\t\t\tint pv = pts[best_j].peak_v;
\t\t\tbool lifting = (pv * 100 < cd->thp_slots[si].peak_v * 55) ||
\t\t\t\t       (pv * 100 < cd->thp_slots[si].max_peak * 40);

\t\t\tused_pts[best_j] = true;
\t\t\tif (pv > cd->thp_slots[si].max_peak)
\t\t\t\tcd->thp_slots[si].max_peak = pv;
\t\t\tcd->thp_slots[si].peak_v = pv;

\t\t\tif (lifting) {
\t\t\t\t/* Freeze coordinate during rapid lift-off collapse to prevent flings */
\t\t\t\tpx = cd->thp_slots[si].x;
\t\t\t\tpy = cd->thp_slots[si].y;
\t\t\t} else {
\t\t\t\tif (!cd->thp_slots[si].dragging) {
\t\t\t\t\ts64 dx = px - cd->thp_slots[si].down_x;
\t\t\t\t\ts64 dy = py - cd->thp_slots[si].down_y;

\t\t\t\t\tif (dx * dx + dy * dy < GOODIX_THP_TAP_LOCK_SQ) {
\t\t\t\t\t\tpx = cd->thp_slots[si].down_x;
\t\t\t\t\t\tpy = cd->thp_slots[si].down_y;
\t\t\t\t\t} else {
\t\t\t\t\t\tcd->thp_slots[si].dragging = true;
\t\t\t\t\t}
\t\t\t\t}
\t\t\t\tif (cd->thp_slots[si].dragging) {
\t\t\t\t\tint alpha;

\t\t\t\t\tif (best_dsq < 100)
\t\t\t\t\t\talpha = 65;
\t\t\t\t\telse if (best_dsq < 1225)
\t\t\t\t\t\talpha = 65 + (int)(((int)int_sqrt((unsigned long)best_dsq) - 10) * 35 / 25);
\t\t\t\t\telse
\t\t\t\t\t\talpha = 100;
\t\t\t\t\tpx = (alpha * px + (100 - alpha) * cd->thp_slots[si].x + 50) / 100;
\t\t\t\t\tpy = (alpha * py + (100 - alpha) * cd->thp_slots[si].y + 50) / 100;
\t\t\t\t}
\t\t\t}
\t\t\tcd->thp_slots[si].x = px;
\t\t\tcd->thp_slots[si].y = py;
\t\t\tcd->thp_slots[si].maj = pts[best_j].maj;
\t\t\tcd->thp_slots[si].miss = 0;
\t\t} else {
\t\t\tcd->thp_slots[si].miss++;
\t\t\tif (cd->thp_slots[si].miss >= GOODIX_THP_MISS_REL) {
\t\t\t\tif (cd->thp_up_cnt < GOODIX_THP_MAX_SLOTS) {
\t\t\t\t\tcd->thp_recent_ups[cd->thp_up_cnt].ts = now;
\t\t\t\t\tcd->thp_recent_ups[cd->thp_up_cnt].x = cd->thp_slots[si].x;
\t\t\t\t\tcd->thp_recent_ups[cd->thp_up_cnt].y = cd->thp_slots[si].y;
\t\t\t\t\tcd->thp_up_cnt++;
\t\t\t\t}
\t\t\t\tcd->thp_slots[si].active = false;
\t\t\t}
\t\t}
\t}

\t/* Allocate new slots for unmatched touches (with 60ms rebound guard) */
\tfor (j = 0; j < pt_cnt; j++) {
\t\tbool rebound = false;

\t\tif (used_pts[j])
\t\t\tcontinue;
\t\tif (pts[j].peak_v < 260) {
\t\t\tfor (i = 0; i < cd->thp_up_cnt; i++) {
\t\t\t\ts64 dx = pts[j].px - cd->thp_recent_ups[i].x;
\t\t\t\ts64 dy = pts[j].py - cd->thp_recent_ups[i].y;

\t\t\t\tif (dx * dx + dy * dy < GOODIX_THP_REBOUND_SQ) {
\t\t\t\t\trebound = true;
\t\t\t\t\tbreak;
\t\t\t\t}
\t\t\t}
\t\t}
\t\tif (rebound)
\t\t\tcontinue;
\t\tfor (si = 0; si < GOODIX_THP_MAX_SLOTS; si++) {
\t\t\tif (!cd->thp_slots[si].active) {
\t\t\t\tcd->thp_slots[si].active = true;
\t\t\t\tcd->thp_slots[si].x = pts[j].px;
\t\t\t\tcd->thp_slots[si].y = pts[j].py;
\t\t\t\tcd->thp_slots[si].down_x = pts[j].px;
\t\t\t\tcd->thp_slots[si].down_y = pts[j].py;
\t\t\t\tcd->thp_slots[si].maj = pts[j].maj;
\t\t\t\tcd->thp_slots[si].peak_v = pts[j].peak_v;
\t\t\t\tcd->thp_slots[si].max_peak = pts[j].peak_v;
\t\t\t\tcd->thp_slots[si].dragging = false;
\t\t\t\tcd->thp_slots[si].miss = 0;
\t\t\t\tbreak;
\t\t\t}
\t\t}
\t}

\tfor (si = 0; si < GOODIX_THP_MAX_SLOTS; si++) {
\t\tif (!cd->thp_slots[si].active)
\t\t\tcontinue;
\t\tinput_mt_slot(cd->input_dev, si);
\t\tinput_mt_report_slot_state(cd->input_dev, MT_TOOL_FINGER, true);
\t\ttouchscreen_report_pos(cd->input_dev, &cd->props,
\t\t\t\t       cd->thp_slots[si].x, cd->thp_slots[si].y, true);
\t\tinput_report_abs(cd->input_dev, ABS_MT_TOUCH_MAJOR,
\t\t\t\t cd->thp_slots[si].maj);
\t}
\tinput_mt_sync_frame(cd->input_dev);
\tinput_sync(cd->input_dev);
}

static irqreturn_t goodix_berlin_irq(int irq, void *data)
{
\tstruct goodix_berlin_core *cd = data;
\tint error;

\tif (cd->thp_mode && !cd->gesture) {
\t\tgoodix_berlin_thp_irq(cd);
\t\treturn IRQ_HANDLED;
\t}"""

replace_once(GOODIX_C, OLD_GOODIX_IRQ, NEW_GOODIX_IRQ, "goodix_berlin_core.c add IRQ-synced GT9916K THP handler")

OLD_GOODIX_PROBE = """\terror = goodix_berlin_get_ic_info(cd);
\tif (error) {
\t\tdev_err(dev, "invalid ic info, abort");
\t\treturn error;
\t}

\terror = goodix_berlin_input_dev_config(cd, id);"""

NEW_GOODIX_PROBE = """\terror = goodix_berlin_get_ic_info(cd);
\tif (error) {
\t\tdev_err(dev, "invalid ic info, abort");
\t\treturn error;
\t}

\terror = goodix_berlin_thp_init(cd);
\tif (error)
\t\treturn error;

\terror = goodix_berlin_input_dev_config(cd, id);"""

replace_once(GOODIX_C, OLD_GOODIX_PROBE, NEW_GOODIX_PROBE, "goodix_berlin_core.c hook goodix_berlin_thp_init in probe")

OLD_GOODIX_RESUME = """\terror = goodix_berlin_power_on(cd);
\tif (error)
\t\treturn error;

\tenable_irq(cd->irq);"""

NEW_GOODIX_RESUME = """\terror = goodix_berlin_power_on(cd);
\tif (error)
\t\treturn error;

\tif (cd->thp_mode)
\t\tgoodix_thp_recal(cd);
\tenable_irq(cd->irq);"""

replace_once(GOODIX_C, OLD_GOODIX_RESUME, NEW_GOODIX_RESUME, "goodix_berlin_core.c recalibrate THP on resume")

OLD_GOODIX_PANEL_DIS = """\t/* Lift a finger still down as the screen goes off. */
\tgoodix_berlin_report_state(cd, 0);"""

NEW_GOODIX_PANEL_DIS = """\t/* Lift a finger still down as the screen goes off. */
\tgoodix_berlin_report_state(cd, 0);
\tif (cd->thp_mode)
\t\tgoodix_thp_reset_state(cd);"""

replace_once(GOODIX_C, OLD_GOODIX_PANEL_DIS, NEW_GOODIX_PANEL_DIS, "goodix_berlin_core.c reset THP slots on panel disable")

OLD_GOODIX_WAKE = """\tdisable_irq(cd->irq);
\tcd->gesture = false;
\tgoodix_berlin_request_handle_reset(cd);
\tenable_irq(cd->irq);"""

NEW_GOODIX_WAKE = """\tdisable_irq(cd->irq);
\tcd->gesture = false;
\tif (cd->thp_mode)
\t\tgoodix_thp_recal(cd);
\tgoodix_berlin_request_handle_reset(cd);
\tenable_irq(cd->irq);"""

replace_once(GOODIX_C, OLD_GOODIX_WAKE, NEW_GOODIX_WAKE, "goodix_berlin_core.c recalibrate THP on wake")

# 5ab. Install BOE ILI97701A 1440x3168 DSC DSI panel driver
PANEL_BOE_SRC = r"""// SPDX-License-Identifier: GPL-2.0-only
/*
 * BOE ILI97701A 6.82" 1440x3168 10-bpc DSC 1.1 AMOLED DSI command-mode panel
 * (Lenovo Legion Y70 2026 / avr / XT2611-1)
 * Supports 120 Hz (preferred), 144 Hz, 90 Hz, and 60 Hz (stock v2 timings),
 * plus /dev/fp_illumination for optical under-display fingerprint capture.
 */

#include <linux/backlight.h>
#include <linux/delay.h>
#include <linux/device.h>
#include <linux/fp_illumination.h>
#include <linux/fs.h>
#include <linux/gpio/consumer.h>
#include <linux/kref.h>
#include <linux/miscdevice.h>
#include <linux/mod_devicetable.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/regulator/consumer.h>
#include <linux/slab.h>
#include <linux/uaccess.h>
#include <linux/workqueue.h>

#include <drm/display/drm_dsc.h>
#include <drm/display/drm_dsc_helper.h>
#include <drm/drm_connector.h>
#include <drm/drm_crtc.h>
#include <drm/drm_mipi_dsi.h>
#include <drm/drm_modes.h>
#include <drm/drm_panel.h>
#include <video/mipi_display.h>

#define ILI97701A_MAX_BRIGHTNESS	16180
#define ILI97701A_DEFAULT_BRIGHTNESS	7001
#define ILI97701A_FP_TIMEOUT_MS		30000

static const struct regulator_bulk_data boe_ili97701a_supplies[] = {
	{ .supply = "vddio" },
	{ .supply = "vdd" },
	{ .supply = "vci" },
};

enum { VDDIO, VDD, VCI };

/*
 * 1440x3168 command mode, htotal=1482 (hfp=14, hpw=14, hbp=14), vbp=40, vpw=2.
 * vbp+vpw=42 > kaanapali min_prefill_lines (35) so DPU _dpu_plane_calc_bw()
 * does not multiply plane bandwidth by 35/6 and hit -E2BIG on 2+ planes.
 * With RGB101010 + 8 bpp DSC 1.1 across 4 lanes:
 *   new_hdisplay = 1440 * 8 / 30 = 384, new_htotal = 426
 *   120 Hz (vtotal=3220): bitclk = 1,234,548,000 Hz (~1.234 GHz stock)
 *   144 Hz (vtotal=3220): bitclk = 1,481,457,600 Hz (~1.480 GHz stock)
 *    90 Hz (vtotal=3220): bitclk =   925,911,000 Hz (~925 MHz stock)
 *    60 Hz (vtotal=6440): bitclk = 1,234,548,000 Hz (~1.234 GHz stock)
 */
#define ILI97701A_MODE(_fps, _vtotal) {					\
	.clock = (1440 + 14 + 14 + 14) * (_vtotal) * (_fps) / 1000,	\
	.hdisplay = 1440,						\
	.hsync_start = 1440 + 14,					\
	.hsync_end = 1440 + 14 + 14,					\
	.htotal = 1440 + 14 + 14 + 14,					\
	.vdisplay = 3168,						\
	.vsync_start = (_vtotal) - 40 - 2,				\
	.vsync_end = (_vtotal) - 40,					\
	.vtotal = (_vtotal),						\
	.width_mm = 72,							\
	.height_mm = 157,						\
	.type = DRM_MODE_TYPE_DRIVER,					\
}

struct boe_ili97701a_rate {
	struct drm_display_mode mode;
	u16 fps;
};

static const struct boe_ili97701a_rate boe_ili97701a_rates[] = {
	{ ILI97701A_MODE(120, 3220), 120 },
	{ ILI97701A_MODE(144, 3220), 144 },
	{ ILI97701A_MODE(90,  3220),  90 },
	{ ILI97701A_MODE(60,  6440),  60 },
};

struct boe_ili97701a;

struct boe_ili97701a_fp {
	struct kref refs;
	struct mutex lock;
	struct miscdevice misc;
	struct delayed_work timeout;
	struct boe_ili97701a *ctx;
	bool opened;
	bool panel_on;
	bool active;
	bool registered;
};

struct boe_ili97701a {
	struct drm_panel panel;
	struct mipi_dsi_device *dsi;
	struct drm_connector *connector;
	struct drm_dsc_config dsc;
	struct regulator_bulk_data *supplies;
	struct gpio_desc *reset_gpio;
	struct boe_ili97701a_fp *fp;
	bool powered;
	bool boot_checked;
	bool boot_live;
};

static inline struct boe_ili97701a *to_boe_ili97701a(struct drm_panel *panel)
{
	return container_of(panel, struct boe_ili97701a, panel);
}

static u16 boe_ili97701a_fp_level(struct boe_ili97701a_fp *fp)
{
	if (!fp->ctx || !fp->ctx->panel.backlight)
		return 0;
	return backlight_get_brightness(fp->ctx->panel.backlight);
}

static int boe_ili97701a_fp_off_locked(struct boe_ili97701a_fp *fp)
{
	struct boe_ili97701a *ctx = fp->ctx;

	cancel_delayed_work(&fp->timeout);
	if (!ctx || !fp->panel_on) {
		fp->active = false;
		return 0;
	}
	if (!fp->active)
		return 0;
	fp->active = false;
	return mipi_dsi_dcs_set_display_brightness_large(ctx->dsi,
							 boe_ili97701a_fp_level(fp));
}

static int boe_ili97701a_fp_on_locked(struct boe_ili97701a_fp *fp)
{
	struct boe_ili97701a *ctx = fp->ctx;
	u16 level = boe_ili97701a_fp_level(fp);
	int ret;

	if (!fp->panel_on || !level)
		return -EHOSTDOWN;
	if (fp->active)
		return 0;
	ret = mipi_dsi_dcs_set_display_brightness_large(ctx->dsi,
							ILI97701A_MAX_BRIGHTNESS);
	if (ret)
		return ret;
	fp->active = true;
	mod_delayed_work(system_dfl_wq, &fp->timeout,
			 msecs_to_jiffies(ILI97701A_FP_TIMEOUT_MS));
	return 0;
}

static void boe_ili97701a_fp_timeout(struct work_struct *work)
{
	struct boe_ili97701a_fp *fp = container_of(to_delayed_work(work),
						   struct boe_ili97701a_fp, timeout);

	mutex_lock(&fp->lock);
	if (boe_ili97701a_fp_off_locked(fp) && fp->ctx)
		dev_err(&fp->ctx->dsi->dev, "Failed to restore fingerprint illumination\n");
	mutex_unlock(&fp->lock);
}

static void boe_ili97701a_fp_panel(struct boe_ili97701a_fp *fp, bool on)
{
	if (!fp)
		return;
	mutex_lock(&fp->lock);
	if (!on) {
		boe_ili97701a_fp_off_locked(fp);
		cancel_delayed_work(&fp->timeout);
		fp->active = false;
	}
	fp->panel_on = on;
	mutex_unlock(&fp->lock);
}

static void boe_ili97701a_fp_free(struct kref *refs)
{
	struct boe_ili97701a_fp *fp = container_of(refs, struct boe_ili97701a_fp, refs);

	mutex_destroy(&fp->lock);
	kfree(fp);
}

static int boe_ili97701a_fp_open(struct inode *inode, struct file *file)
{
	struct boe_ili97701a_fp *fp = container_of(file->private_data,
						   struct boe_ili97701a_fp, misc);
	int ret = 0;

	mutex_lock(&fp->lock);
	if (!fp->ctx)
		ret = -ENODEV;
	else if (fp->opened || fp->active)
		ret = -EBUSY;
	else {
		fp->opened = true;
		kref_get(&fp->refs);
		file->private_data = fp;
	}
	mutex_unlock(&fp->lock);
	return ret ?: nonseekable_open(inode, file);
}

static int boe_ili97701a_fp_release(struct inode *inode, struct file *file)
{
	struct boe_ili97701a_fp *fp = file->private_data;

	mutex_lock(&fp->lock);
	boe_ili97701a_fp_off_locked(fp);
	fp->opened = false;
	mutex_unlock(&fp->lock);
	kref_put(&fp->refs, boe_ili97701a_fp_free);
	return 0;
}

static long boe_ili97701a_fp_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	struct boe_ili97701a_fp *fp = file->private_data;
	struct fp_illumination_info info = {
		.version = 1,
		.panel_width = 1440,
		.panel_height = 3168,
		.max_duration_ms = ILI97701A_FP_TIMEOUT_MS,
		.compatible = "boe,ili97701a",
	};
	u32 on;
	int ret = 0;

	mutex_lock(&fp->lock);
	if (!fp->ctx) {
		ret = -ENODEV;
		goto out;
	}
	switch (cmd) {
	case FP_ILLUMINATION_GET_INFO:
		info.enabled = fp->active;
		info.panel_on = fp->panel_on;
		if (copy_to_user((void __user *)arg, &info, sizeof(info)))
			ret = -EFAULT;
		break;
	case FP_ILLUMINATION_SET:
		if (copy_from_user(&on, (void __user *)arg, sizeof(on)))
			ret = -EFAULT;
		else if (on > 1)
			ret = -EINVAL;
		else
			ret = on ? boe_ili97701a_fp_on_locked(fp) : boe_ili97701a_fp_off_locked(fp);
		break;
	default:
		ret = -ENOTTY;
	}
out:
	mutex_unlock(&fp->lock);
	return ret;
}

static const struct file_operations boe_ili97701a_fp_fops = {
	.owner = THIS_MODULE,
	.open = boe_ili97701a_fp_open,
	.release = boe_ili97701a_fp_release,
	.unlocked_ioctl = boe_ili97701a_fp_ioctl,
	.compat_ioctl = compat_ptr_ioctl,
};

static void boe_ili97701a_fp_destroy(void *data)
{
	struct boe_ili97701a_fp *fp = data;

	mutex_lock(&fp->lock);
	boe_ili97701a_fp_off_locked(fp);
	fp->ctx = NULL;
	mutex_unlock(&fp->lock);
	if (fp->registered)
		misc_deregister(&fp->misc);
	cancel_delayed_work_sync(&fp->timeout);
	kref_put(&fp->refs, boe_ili97701a_fp_free);
}

static int boe_ili97701a_fp_init(struct boe_ili97701a *ctx)
{
	struct boe_ili97701a_fp *fp;
	int ret;

	fp = kzalloc_obj(*fp);
	if (!fp)
		return -ENOMEM;
	kref_init(&fp->refs);
	mutex_init(&fp->lock);
	INIT_DELAYED_WORK(&fp->timeout, boe_ili97701a_fp_timeout);
	fp->ctx = ctx;
	fp->misc = (struct miscdevice) {
		.minor = MISC_DYNAMIC_MINOR,
		.name = "fp_illumination",
		.fops = &boe_ili97701a_fp_fops,
		.parent = &ctx->dsi->dev,
		.mode = 0600,
	};
	ret = misc_register(&fp->misc);
	if (ret) {
		kref_put(&fp->refs, boe_ili97701a_fp_free);
		return ret;
	}
	fp->registered = true;
	ctx->fp = fp;
	return devm_add_action_or_reset(&ctx->dsi->dev, boe_ili97701a_fp_destroy, fp);
}

static int boe_ili97701a_power_on(struct boe_ili97701a *ctx)
{
	int ret;

	if (ctx->powered)
		return 0;

	ret = regulator_enable(ctx->supplies[VDDIO].consumer);
	if (ret)
		return ret;
	usleep_range(1000, 2000);

	ret = regulator_enable(ctx->supplies[VDD].consumer);
	if (ret)
		goto err_vddio;
	usleep_range(1000, 2000);

	ret = regulator_enable(ctx->supplies[VCI].consumer);
	if (ret)
		goto err_vdd;

	ctx->powered = true;
	return 0;

err_vdd:
	regulator_disable(ctx->supplies[VDD].consumer);
err_vddio:
	regulator_disable(ctx->supplies[VDDIO].consumer);
	return ret;
}

static void boe_ili97701a_power_off(struct boe_ili97701a *ctx)
{
	if (!ctx->powered)
		return;

	usleep_range(1000, 2000);
	regulator_disable(ctx->supplies[VCI].consumer);
	usleep_range(1000, 2000);
	regulator_disable(ctx->supplies[VDD].consumer);
	usleep_range(1000, 2000);
	regulator_disable(ctx->supplies[VDDIO].consumer);
	ctx->powered = false;
}

static void boe_ili97701a_reset(struct boe_ili97701a *ctx)
{
	/* Stock reset sequence: <0 3 1 1 0 1 1 20> (GPIO_ACTIVE_LOW) */
	gpiod_direction_output(ctx->reset_gpio, 1);
	usleep_range(3000, 4000);
	gpiod_set_value_cansleep(ctx->reset_gpio, 0);
	usleep_range(1000, 2000);
	gpiod_set_value_cansleep(ctx->reset_gpio, 1);
	usleep_range(1000, 2000);
	gpiod_set_value_cansleep(ctx->reset_gpio, 0);
	msleep(20);
}

static const struct boe_ili97701a_rate *
boe_ili97701a_find_rate(const struct drm_display_mode *mode)
{
	unsigned int i;

	for (i = 0; i < ARRAY_SIZE(boe_ili97701a_rates); i++)
		if (drm_mode_match(mode, &boe_ili97701a_rates[i].mode,
				   DRM_MODE_MATCH_TIMINGS | DRM_MODE_MATCH_CLOCK))
			return &boe_ili97701a_rates[i];

	return &boe_ili97701a_rates[0];
}

static const struct boe_ili97701a_rate *
boe_ili97701a_get_rate(struct boe_ili97701a *ctx)
{
	const struct drm_connector_state *conn_state;

	if (!ctx->connector)
		return &boe_ili97701a_rates[0];

	conn_state = ctx->connector->state;
	if (!conn_state || !conn_state->crtc || !conn_state->crtc->state)
		return &boe_ili97701a_rates[0];

	return boe_ili97701a_find_rate(&conn_state->crtc->state->mode);
}

/* Exact Motorola stock BOE ILI97701A v2 timing-switch DCS sequences */
static void boe_ili97701a_set_rate(struct mipi_dsi_multi_context *dsi_ctx,
				   const struct boe_ili97701a_rate *rate)
{
	switch (rate->fps) {
	case 144:
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xff, 0x5a, 0xa5, 0x00);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0x60, 0x01);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0x53, 0x20);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xff, 0x5a, 0xa5, 0x2d);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0x84, 0x00);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xcd, 0x01);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xff, 0x5a, 0xa5, 0x24);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0x85, 0x31, 0x00);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0x86, 0x31, 0x00);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xff, 0x5a, 0xa5, 0x02);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xab, 0x20, 0x83);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xff, 0x5a, 0xa5, 0x00);
		break;
	case 90:
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xff, 0x5a, 0xa5, 0x00);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0x60, 0x02);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0x53, 0x20);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xff, 0x5a, 0xa5, 0x2d);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0x85, 0x00);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xcd, 0x01);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xff, 0x5a, 0xa5, 0x24);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0x85, 0x31, 0x00);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0x86, 0x31, 0x00);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xff, 0x5a, 0xa5, 0x02);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xab, 0xb0, 0x82);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xff, 0x5a, 0xa5, 0x00);
		break;
	case 60:
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xff, 0x5a, 0xa5, 0x00);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0x60, 0x00);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0x53, 0x20);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xff, 0x5a, 0xa5, 0x2d);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0x83, 0x01);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xf2, 0x01);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xcd, 0x01);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xff, 0x5a, 0xa5, 0x24);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0x85, 0x31, 0x00);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0x86, 0x31, 0x00);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xff, 0x5a, 0xa5, 0x02);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xab, 0xb0, 0x82);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xff, 0x5a, 0xa5, 0x00);
		break;
	default: /* 120 Hz */
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xff, 0x5a, 0xa5, 0x00);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0x60, 0x00);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0x53, 0x20);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xff, 0x5a, 0xa5, 0x2d);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0x83, 0x00);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xf2, 0x00);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xcd, 0x01);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xff, 0x5a, 0xa5, 0x24);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0x85, 0x31, 0x00);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0x86, 0x31, 0x00);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xff, 0x5a, 0xa5, 0x02);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xab, 0xb0, 0x82);
		mipi_dsi_dcs_write_seq_multi(dsi_ctx, 0xff, 0x5a, 0xa5, 0x00);
		break;
	}
}

static u16 boe_ili97701a_target_bl(struct boe_ili97701a *ctx)
{
	u16 bl = ILI97701A_DEFAULT_BRIGHTNESS;

	if (ctx->panel.backlight) {
		u16 cur = backlight_get_brightness(ctx->panel.backlight);

		if (cur > 0)
			bl = cur;
	}
	return bl;
}

static int boe_ili97701a_on(struct boe_ili97701a *ctx,
			    const struct boe_ili97701a_rate *rate)
{
	struct mipi_dsi_multi_context dsi_ctx = { .dsi = ctx->dsi };
	u16 bl = boe_ili97701a_target_bl(ctx);

	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x5a, 0xa5, 0x07);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x8a, 0x01);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x8b, 0xa0, 0x21);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x81, 0x00, 0x00, 0x00, 0x00, 0x00, 0x11, 0x00, 0x00, 0xab, 0x30, 0x80, 0x0c, 0x60, 0x05, 0xa0, 0x00, 0x16, 0x02, 0xd0, 0x02, 0xd0, 0x02, 0x00, 0x02, 0x68, 0x00, 0x20, 0x02, 0x68, 0x00, 0x0a, 0x00, 0x0c, 0x04, 0x93, 0x03, 0x78, 0x18, 0x00, 0x10, 0xf0, 0x07, 0x10, 0x20, 0x00, 0x06, 0x0f, 0x0f, 0x33, 0x0e, 0x1c, 0x2a, 0x38, 0x46, 0x54, 0x62, 0x69, 0x70, 0x77, 0x79, 0x7b, 0x7d, 0x7e, 0x01, 0x02, 0x22, 0x00, 0x2a, 0x40, 0x2a, 0xbe, 0x3a, 0xfc, 0x3a, 0xfa, 0x3a, 0xf8, 0x3b, 0x38, 0x3b, 0x78, 0x3b, 0xb6, 0x4b, 0xf6, 0x4c, 0x34, 0x4c, 0x74, 0x5c, 0x74, 0x8c, 0xf4, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x5a, 0xa5, 0x07);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x8a, 0x01);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x8b, 0xa0, 0x21);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x5a, 0xa5, 0x31);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xd0, 0x80);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x5a, 0xa5, 0x08);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xc8, 0x62);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x5a, 0xa5, 0x21);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xa4, 0x38);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x5a, 0xa5, 0x23);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x85, 0x15);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x5a, 0xa5, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x5e, 0x01);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x60, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x61, 0x0f);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x6d, 0x01);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x35, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x53, 0x20);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x51, 0x00, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x5a, 0xa5, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x5a, 0xa5, 0x03);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xbd, 0x91);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x5a, 0xa5, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x5a, 0xa5, 0x1e);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xc0, 0x10);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xc1, 0x70, 0x9c, 0xc9);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xc2, 0xff, 0xff, 0xff, 0x78, 0xe5, 0x7a, 0xf0);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xc5, 0x44, 0x00, 0x00, 0x44, 0x00, 0x00, 0x44, 0x00, 0x00, 0x44, 0x00, 0x00, 0x44, 0x00, 0x00, 0x42, 0x02, 0xeb, 0x21, 0x23, 0x90, 0x10, 0x08, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xc7, 0x55, 0xff, 0xff, 0x55, 0xff, 0xff, 0x54, 0x10, 0xff, 0x43, 0x80, 0x80, 0x44, 0x00, 0x00, 0x33, 0x90, 0x6b, 0x32, 0x0c, 0xae, 0x20, 0x50, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xc8, 0x44, 0x00, 0x00, 0x44, 0x00, 0x00, 0x14, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xc9, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xca, 0xdd, 0xdd, 0xdc, 0xdd, 0xe2, 0xe2, 0xf2, 0xfd, 0xf8, 0xf8, 0xf2, 0xfb, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xcb, 0xe4, 0xe4, 0xe1, 0xe4, 0xe6, 0xe7, 0xf6, 0xff, 0xfb, 0xfb, 0xeb, 0xf0, 0xf2, 0xff, 0xfe, 0xfb, 0xff, 0xf9, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xcc, 0xd3, 0xd3, 0xd1, 0xd4, 0xda, 0xdb, 0xf1, 0xff, 0xf9, 0xf9, 0xe9, 0xed, 0xef, 0xf1, 0xf4, 0xf5, 0xf4, 0xf4, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x5a, 0xa5, 0x24);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x80, 0x0e);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x81, 0x11);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x84, 0x1f);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x5a, 0xa5, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x95, 0xff);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x96, 0x0b);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x97, 0x40);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x98, 0x02);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x99, 0xd0);

	boe_ili97701a_set_rate(&dsi_ctx, rate);

	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x5a, 0xa5, 0x08);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xd2, 0x01);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xd3, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xd4, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xed, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xee, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x5a, 0xa5, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x5a, 0xa5, 0x2d);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x97, 0x03);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xb1, 0x03);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x98, 0x03, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x99, 0x05, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x9a, 0x0b, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x9b, 0x17, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xa0, 0x00, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xa1, 0x01, 0x02);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x5a, 0xa5, 0x08);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xf5, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xf6, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xf7, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x5a, 0xa5, 0x2d);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xce, 0x55);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x5a, 0xa5, 0x00);
	mipi_dsi_dcs_exit_sleep_mode_multi(&dsi_ctx);
	mipi_dsi_msleep(&dsi_ctx, 120);
	mipi_dsi_dcs_set_display_on_multi(&dsi_ctx);
	mipi_dsi_msleep(&dsi_ctx, 20);
	mipi_dsi_dcs_write_var_seq_multi(&dsi_ctx, 0x51, (bl >> 8) & 0xff, bl & 0xff);

	return dsi_ctx.accum_err;
}

static int boe_ili97701a_prepare(struct drm_panel *panel)
{
	struct boe_ili97701a *ctx = to_boe_ili97701a(panel);
	struct device *dev = &ctx->dsi->dev;
	const struct boe_ili97701a_rate *rate = boe_ili97701a_get_rate(ctx);
	struct drm_dsc_picture_parameter_set pps;
	u8 pwr = 0, bl_reg[2] = { 0, 0 }, id[3] = { 0, 0, 0 };
	ssize_t r;
	int ret;

	ret = boe_ili97701a_power_on(ctx);
	if (ret) {
		dev_err(dev, "failed to power on panel: %d\n", ret);
		return ret;
	}

	ctx->dsi->mode_flags |= MIPI_DSI_MODE_LPM;

	if (!ctx->boot_checked) {
		ctx->boot_checked = true;
		r = mipi_dsi_dcs_read(ctx->dsi, MIPI_DCS_GET_POWER_MODE, &pwr, 1);
		mipi_dsi_dcs_read(ctx->dsi, MIPI_DCS_GET_DISPLAY_BRIGHTNESS, bl_reg, 2);
		mipi_dsi_dcs_read(ctx->dsi, 0xda, &id[0], 1);
		mipi_dsi_dcs_read(ctx->dsi, 0xdb, &id[1], 1);
		mipi_dsi_dcs_read(ctx->dsi, 0xdc, &id[2], 1);
		dev_info(dev, "BOE boot probe: pwr=0x%02x bl=0x%02x%02x id=%02x.%02x.%02x (r=%zd) rate=%uHz\n",
			 pwr, bl_reg[0], bl_reg[1], id[0], id[1], id[2], r, rate->fps);
		if (r >= 0 && pwr == 0x9c) {
			dev_info(dev, "BOE panel already lit by bootloader (0x9c), keeping live\n");
			ctx->boot_live = true;
			if (rate->fps != 120) {
				struct mipi_dsi_multi_context dsi_ctx = { .dsi = ctx->dsi };

				boe_ili97701a_set_rate(&dsi_ctx, rate);
			}
			ctx->dsi->mode_flags &= ~MIPI_DSI_MODE_LPM;
			boe_ili97701a_fp_panel(ctx->fp, true);
			return 0;
		}
	} else if (ctx->boot_live) {
		struct mipi_dsi_multi_context dsi_ctx = { .dsi = ctx->dsi };
		u16 bl = boe_ili97701a_target_bl(ctx);

		dev_info(dev, "BOE wake/modeset -> %u Hz\n", rate->fps);
		boe_ili97701a_set_rate(&dsi_ctx, rate);
		mipi_dsi_dcs_exit_sleep_mode_multi(&dsi_ctx);
		mipi_dsi_msleep(&dsi_ctx, 120);
		mipi_dsi_dcs_set_display_on_multi(&dsi_ctx);
		mipi_dsi_msleep(&dsi_ctx, 20);
		mipi_dsi_dcs_write_var_seq_multi(&dsi_ctx, 0x51, (bl >> 8) & 0xff, bl & 0xff);
		ctx->dsi->mode_flags &= ~MIPI_DSI_MODE_LPM;
		if (!dsi_ctx.accum_err)
			boe_ili97701a_fp_panel(ctx->fp, true);
		return dsi_ctx.accum_err;
	}

	boe_ili97701a_reset(ctx);

	ret = boe_ili97701a_on(ctx, rate);
	if (ret) {
		dev_err(dev, "failed to initialize panel: %d\n", ret);
		goto err_power_off;
	}

	drm_dsc_pps_payload_pack(&pps, &ctx->dsc);
	ret = mipi_dsi_picture_parameter_set(ctx->dsi, &pps);
	if (ret) {
		dev_err(dev, "failed to transmit PPS: %d\n", ret);
		goto err_power_off;
	}

	r = mipi_dsi_dcs_read(ctx->dsi, MIPI_DCS_GET_POWER_MODE, &pwr, 1);
	mipi_dsi_dcs_read(ctx->dsi, MIPI_DCS_GET_DISPLAY_BRIGHTNESS, bl_reg, 2);
	dev_info(dev, "BOE post-init: pwr=0x%02x bl=0x%02x%02x (r=%zd) rate=%uHz\n",
		 pwr, bl_reg[0], bl_reg[1], r, rate->fps);

	ctx->dsi->mode_flags &= ~MIPI_DSI_MODE_LPM;
	boe_ili97701a_fp_panel(ctx->fp, true);
	return 0;

err_power_off:
	ctx->dsi->mode_flags &= ~MIPI_DSI_MODE_LPM;
	gpiod_set_value_cansleep(ctx->reset_gpio, 1);
	boe_ili97701a_power_off(ctx);
	return ret;
}

static int boe_ili97701a_disable(struct drm_panel *panel)
{
	struct boe_ili97701a *ctx = to_boe_ili97701a(panel);
	struct mipi_dsi_multi_context dsi_ctx = { .dsi = ctx->dsi };

	boe_ili97701a_fp_panel(ctx->fp, false);

	if (!ctx->powered)
		return 0;

	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x5a, 0xa5, 0x00);
	mipi_dsi_dcs_set_display_off_multi(&dsi_ctx);
	mipi_dsi_msleep(&dsi_ctx, 20);

	return dsi_ctx.accum_err;
}

static int boe_ili97701a_unprepare(struct drm_panel *panel)
{
	struct boe_ili97701a *ctx = to_boe_ili97701a(panel);
	struct mipi_dsi_multi_context dsi_ctx = { .dsi = ctx->dsi };

	boe_ili97701a_fp_panel(ctx->fp, false);

	if (!ctx->powered)
		return 0;

	mipi_dsi_dcs_enter_sleep_mode_multi(&dsi_ctx);
	mipi_dsi_msleep(&dsi_ctx, 190);
	if (dsi_ctx.accum_err)
		dev_err(&ctx->dsi->dev, "failed to enter sleep mode: %d\n",
			dsi_ctx.accum_err);

	if (ctx->boot_live)
		return 0;

	gpiod_set_value_cansleep(ctx->reset_gpio, 1);
	boe_ili97701a_power_off(ctx);
	return 0;
}

static int boe_ili97701a_set_refresh(struct drm_panel *panel,
				     const struct drm_display_mode *mode)
{
	struct boe_ili97701a *ctx = to_boe_ili97701a(panel);
	struct mipi_dsi_multi_context dsi_ctx = { .dsi = ctx->dsi };
	const struct boe_ili97701a_rate *rate = boe_ili97701a_find_rate(mode);

	if (!ctx->panel.prepared)
		return -ENODEV;

	boe_ili97701a_set_rate(&dsi_ctx, rate);
	return dsi_ctx.accum_err;
}

/* 120 <-> 60 Hz share the exact 1.234 GHz DSI bitclk (seamless); 144/90 Hz re-lock PLL */
static bool boe_ili97701a_can_set_refresh(struct drm_panel *panel,
					  const struct drm_display_mode *old,
					  const struct drm_display_mode *new)
{
	int old_hz = drm_mode_vrefresh(old);
	int new_hz = drm_mode_vrefresh(new);

	return (old_hz == 60 || old_hz == 120) &&
	       (new_hz == 60 || new_hz == 120);
}

static int boe_ili97701a_get_modes(struct drm_panel *panel,
				   struct drm_connector *connector)
{
	struct boe_ili97701a *ctx = to_boe_ili97701a(panel);
	struct drm_display_mode *mode;
	unsigned int i;

	ctx->connector = connector;

	for (i = 0; i < ARRAY_SIZE(boe_ili97701a_rates); i++) {
		mode = drm_mode_duplicate(connector->dev, &boe_ili97701a_rates[i].mode);
		if (!mode)
			return -ENOMEM;

		if (i == 0)
			mode->type |= DRM_MODE_TYPE_PREFERRED;

		drm_mode_set_name(mode);
		drm_mode_probed_add(connector, mode);
	}

	connector->display_info.width_mm = 72;
	connector->display_info.height_mm = 157;

	return ARRAY_SIZE(boe_ili97701a_rates);
}

static const struct drm_panel_funcs boe_ili97701a_panel_funcs = {
	.prepare = boe_ili97701a_prepare,
	.disable = boe_ili97701a_disable,
	.unprepare = boe_ili97701a_unprepare,
	.get_modes = boe_ili97701a_get_modes,
	.set_refresh = boe_ili97701a_set_refresh,
	.can_set_refresh = boe_ili97701a_can_set_refresh,
};

static int boe_ili97701a_bl_update_status(struct backlight_device *bl)
{
	struct mipi_dsi_device *dsi = bl_get_data(bl);
	struct boe_ili97701a *ctx = mipi_dsi_get_drvdata(dsi);
	u16 brightness = backlight_get_brightness(bl);

	if (!ctx->panel.prepared)
		return 0;

	if (ctx->fp) {
		int ret = 0;

		mutex_lock(&ctx->fp->lock);
		if (!ctx->fp->active)
			ret = mipi_dsi_dcs_set_display_brightness_large(dsi, brightness);
		mutex_unlock(&ctx->fp->lock);
		return ret;
	}

	return mipi_dsi_dcs_set_display_brightness_large(dsi, brightness);
}

static const struct backlight_ops boe_ili97701a_bl_ops = {
	.update_status = boe_ili97701a_bl_update_status,
};

static struct backlight_device *
boe_ili97701a_create_backlight(struct mipi_dsi_device *dsi)
{
	struct device *dev = &dsi->dev;
	const struct backlight_properties props = {
		.type = BACKLIGHT_RAW,
		.brightness = ILI97701A_DEFAULT_BRIGHTNESS,
		.max_brightness = ILI97701A_MAX_BRIGHTNESS,
	};

	return devm_backlight_device_register(dev, dev_name(dev), dev, dsi,
					      &boe_ili97701a_bl_ops, &props);
}

static int boe_ili97701a_probe(struct mipi_dsi_device *dsi)
{
	struct device *dev = &dsi->dev;
	struct boe_ili97701a *ctx;
	int ret;

	ctx = devm_drm_panel_alloc(dev, struct boe_ili97701a, panel,
				   &boe_ili97701a_panel_funcs,
				   DRM_MODE_CONNECTOR_DSI);
	if (IS_ERR(ctx))
		return PTR_ERR(ctx);

	ret = devm_regulator_bulk_get_const(dev, ARRAY_SIZE(boe_ili97701a_supplies),
					    boe_ili97701a_supplies, &ctx->supplies);
	if (ret)
		return dev_err_probe(dev, ret, "failed to get supplies\n");

	ctx->reset_gpio = devm_gpiod_get(dev, "reset", GPIOD_ASIS);
	if (IS_ERR(ctx->reset_gpio))
		return dev_err_probe(dev, PTR_ERR(ctx->reset_gpio),
				     "failed to get reset-gpios\n");

	ctx->dsi = dsi;
	mipi_dsi_set_drvdata(dsi, ctx);

	dsi->lanes = 4;
	dsi->format = MIPI_DSI_FMT_RGB101010;
	dsi->mode_flags = MIPI_DSI_MODE_DSC_ALL_SLICES_IN_PKT | MIPI_DSI_MODE_DSC_TABLE_E5;

	ctx->panel.prepare_prev_first = true;

	ctx->panel.backlight = boe_ili97701a_create_backlight(dsi);
	if (IS_ERR(ctx->panel.backlight))
		return dev_err_probe(dev, PTR_ERR(ctx->panel.backlight),
				     "failed to create backlight\n");

	ctx->dsc.dsc_version_major = 1;
	ctx->dsc.dsc_version_minor = 1;
	ctx->dsc.slice_height = 22;
	ctx->dsc.slice_width = 720;
	ctx->dsc.slice_count = 2;
	ctx->dsc.bits_per_component = 10;
	ctx->dsc.bits_per_pixel = 8 << 4;
	ctx->dsc.block_pred_enable = true;
	dsi->dsc = &ctx->dsc;

	ret = devm_drm_panel_add(dev, &ctx->panel);
	if (ret)
		return ret;

	ret = boe_ili97701a_fp_init(ctx);
	if (ret)
		return dev_err_probe(dev, ret, "failed to register fp_illumination\n");

	ret = devm_mipi_dsi_attach(dev, dsi);
	if (ret)
		return dev_err_probe(dev, ret, "failed to attach to DSI host\n");

	return 0;
}

static const struct of_device_id boe_ili97701a_of_match[] = {
	{ .compatible = "boe,ili97701a" },
	{ /* sentinel */ }
};
MODULE_DEVICE_TABLE(of, boe_ili97701a_of_match);

static struct mipi_dsi_driver boe_ili97701a_driver = {
	.probe = boe_ili97701a_probe,
	.driver = {
		.name = "panel-boe-ili97701a",
		.of_match_table = boe_ili97701a_of_match,
	},
};
module_mipi_dsi_driver(boe_ili97701a_driver);

MODULE_DESCRIPTION("DRM driver for BOE ILI97701A 1440x3168 DSC panel");
MODULE_LICENSE("GPL");
"""
PANEL_BOE_C.write_text(PANEL_BOE_SRC, encoding="utf-8")
print("[fix_avr] wrote: drivers/gpu/drm/panel/panel-boe-ili97701a.c")

OLD_PANEL_KCFG = """config DRM_PANEL_BOE_TV101WUM_NL6"""
NEW_PANEL_KCFG = """config DRM_PANEL_BOE_ILI97701A
	tristate "BOE ILI97701A 1440x3168 DSC DSI panel"
	depends on OF
	depends on DRM_MIPI_DSI
	depends on BACKLIGHT_CLASS_DEVICE
	select DRM_DISPLAY_HELPER
	select DRM_DISPLAY_DSC_HELPER
	help
	  Say Y here to enable support for the BOE ILI97701A 6.82-inch
	  1440x3168 AMOLED DSI command-mode panel with DSC 1.1 found in the
	  Lenovo Legion Y70 (2026).

config DRM_PANEL_BOE_TV101WUM_NL6"""
replace_once(PANEL_KCONFIG, OLD_PANEL_KCFG, NEW_PANEL_KCFG, "panel/Kconfig add DRM_PANEL_BOE_ILI97701A")

OLD_PANEL_MK = """obj-$(CONFIG_DRM_PANEL_BOE_TV101WUM_NL6) += panel-boe-tv101wum-nl6.o"""
NEW_PANEL_MK = """obj-$(CONFIG_DRM_PANEL_BOE_ILI97701A) += panel-boe-ili97701a.o
obj-$(CONFIG_DRM_PANEL_BOE_TV101WUM_NL6) += panel-boe-tv101wum-nl6.o"""
replace_once(PANEL_MAKEFILE, OLD_PANEL_MK, NEW_PANEL_MK, "panel/Makefile add panel-boe-ili97701a.o")

# 6. Enable built-in TCSR + GPUCC/GXCLKCTL + DISPCC clock controllers in alor.config
OLD_CFG = """CONFIG_CLK_ALOR_GCC=y
CONFIG_PINCTRL_ALOR=y"""

NEW_CFG = """CONFIG_CLK_ALOR_GCC=y
CONFIG_CLK_KAANAPALI_DISPCC=y
CONFIG_CLK_KAANAPALI_GPUCC=y
CONFIG_CLK_KAANAPALI_TCSRCC=y
CONFIG_PINCTRL_ALOR=y"""

replace_once(CFG, OLD_CFG, NEW_CFG, "alor.config enable TCSRCC + GPUCC/GXCLKCTL")

# 7. SimpleDRM + reboot-mode + OVERLAY_FS + SPI/Goodix + Display + Stage 6 Modem/IPA/QRTR/Battmgr
OLD_DEV_CFG = """CONFIG_FRAMEBUFFER_CONSOLE=y
CONFIG_FRAMEBUFFER_CONSOLE_DETECT_PRIMARY=y"""

NEW_DEV_CFG = """# CONFIG_FB_SIMPLE is not set
CONFIG_DRM_SIMPLEDRM=y
CONFIG_DRM_FBDEV_EMULATION=y
CONFIG_FRAMEBUFFER_CONSOLE=y
CONFIG_FRAMEBUFFER_CONSOLE_DETECT_PRIMARY=y
CONFIG_FONTS=y
CONFIG_FONT_TER16x32=y
CONFIG_NVMEM_REBOOT_MODE=y
CONFIG_OVERLAY_FS=y
CONFIG_EROFS_FS_ZIP_DEFLATE=y
CONFIG_EROFS_FS_ZIP_ZSTD=y
CONFIG_SPI_QCOM_GENI=y
CONFIG_TOUCHSCREEN_GOODIX_BERLIN_SPI=y
CONFIG_TOUCHSCREEN_GOODIX_THP=m
CONFIG_DRM_MSM_KMS=y
CONFIG_DRM_MSM_MDSS=y
CONFIG_DRM_MSM_DPU=y
CONFIG_DRM_MSM_DSI=y
CONFIG_DRM_MSM_DSI_7NM_PHY=y
CONFIG_BACKLIGHT_CLASS_DEVICE=y
CONFIG_DRM_PANEL_BOE_ILI97701A=y
CONFIG_RPMSG_QCOM_GLINK_SMEM=y
CONFIG_QRTR=y
CONFIG_QRTR_SMD=y
CONFIG_QRTR_TUN=y
CONFIG_QCOM_PD_MAPPER=m
CONFIG_QCOM_Q6V5_PAS=m
CONFIG_QCOM_IPA=m
CONFIG_RMNET=m
CONFIG_BATTERY_QCOM_BATTMGR=m"""

replace_once(DEV_CFG, OLD_DEV_CFG, NEW_DEV_CFG, "devices/avr/kernel.config Stage 5+6 Display + Modem/IPA/QRTR/Battmgr")

# 8. Stage 7b: Molokai (SM8845) interconnect driver + pstore crash log
#    molokai.c & its dt-bindings from the upstream Molokai ICC series.
MOLOKAI_ICC_C_B64 = (
    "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"
    "JMX/BRqObbM="
)

MOLOKAI_ICC_H_B64 = (
    "eNqVkVFr2zAUhZ/jX3GhL12o4iWj6xhjkMpuahrbWRzK3oRqXccitpRJbkr/fSWbhFDWwV4EV/fTuedchWMoVtFvspQlKoskEag6"
    "WUk03+FysVqS2eQz0ap5hXwNt0VEZoQ2/NniJxiHQTgOYAypbvSOS5CqQ1NqpbDsIIms6523d4h7C12N8MC54nveSFBaoEeh0gbw"
    "gOZ1uPJU96Kh0NSCrbnBKy9ltetIC70hLsQg51/YM1GhXal0BzU/4ARydbLgaC/Dt1uDU6J0CVyJoZz15d7ogxRoLLiI77z2WE85"
    "w70d/7h0F6TlUgFvnL2SGyPd+GI5f4zZiiYxo3eLSeC3FVzISgmsgLFow26TLEqyRcGSbBOvaZ5lMd2wXzRPWZov84d5wu6DC4dL"
    "hf/xwg1RZfPsdvhDdORJKiHV1obnfxP+KXV7tTsGI2bf1pP6Z+C+c4hTVlvv9zh8yEKznLLUH/d3PtNoNPry9UOmODE3vW7bWtvv"
    "7kw3nRcux9+Ep9cfQyfl6fvpRbx+TGh81PLIzb+Qoke+uZWh21IVvAFlqvAO"
)

MOLOKAI_ICC_C.write_bytes(zlib.decompress(base64.b64decode(MOLOKAI_ICC_C_B64)))
MOLOKAI_ICC_H.write_bytes(zlib.decompress(base64.b64decode(MOLOKAI_ICC_H_B64)))

OLD_ICC_KCONFIG = "config INTERCONNECT_QCOM_MSM8909\n"
NEW_ICC_KCONFIG = """config INTERCONNECT_QCOM_MOLOKAI
\ttristate "Qualcomm Molokai interconnect driver"
\tdepends on INTERCONNECT_QCOM_RPMH_POSSIBLE
\tdepends on ARM64 || COMPILE_TEST
\tselect INTERCONNECT_QCOM_RPMH
\tselect INTERCONNECT_QCOM_BCM_VOTER
\tdefault ARCH_QCOM
\thelp
\t  This is a driver for the Qualcomm Network-on-Chip on molokai-based
\t  platforms.

config INTERCONNECT_QCOM_MSM8909
"""
replace_once(ICC_KCONFIG, OLD_ICC_KCONFIG, NEW_ICC_KCONFIG, "icc qcom Kconfig add Molokai")

OLD_ICC_MK = "qnoc-msm8909-objs\t\t\t:= msm8909.o\n"
NEW_ICC_MK = "qnoc-molokai-objs\t\t\t:= molokai.o\nqnoc-msm8909-objs\t\t\t:= msm8909.o\n"
replace_once(ICC_MAKEFILE, OLD_ICC_MK, NEW_ICC_MK, "icc qcom Makefile qnoc-molokai-objs")

OLD_ICC_MK2 = "obj-$(CONFIG_INTERCONNECT_QCOM_MSM8909) += qnoc-msm8909.o\n"
NEW_ICC_MK2 = "obj-$(CONFIG_INTERCONNECT_QCOM_MOLOKAI) += qnoc-molokai.o\nobj-$(CONFIG_INTERCONNECT_QCOM_MSM8909) += qnoc-msm8909.o\n"
replace_once(ICC_MAKEFILE, OLD_ICC_MK2, NEW_ICC_MK2, "icc qcom Makefile molokai obj")

OLD_CFG7B = "CONFIG_BATTERY_QCOM_BATTMGR=m"
NEW_CFG7B = """CONFIG_LOCALVERSION="-avr55"
CONFIG_BATTERY_QCOM_BATTMGR=m
CONFIG_INTERCONNECT_QCOM_MOLOKAI=y
CONFIG_PSTORE=y
CONFIG_PSTORE_CONSOLE=y
CONFIG_PSTORE_RAM=y
CONFIG_SND_SOC_AW88261=m
CONFIG_SND_SOC_AW88461=m
CONFIG_TEE_FP=y"""
replace_once(DEV_CFG, OLD_CFG7B, NEW_CFG7B, "devices/avr/kernel.config molokai icc + pstore + tee_fp + localversion")


# --- fix42: aw88261 reset-gpios pulse (amps don't ACK i2c without it) ---
AW88261 = ROOT / "sound/soc/codecs/aw88261.c"
OLD_AW_INC = "#include <linux/regmap.h>\n#include <linux/regulator/consumer.h>"
NEW_AW_INC = "#include <linux/regmap.h>\n#include <linux/regulator/consumer.h>\n#include <linux/gpio/consumer.h>\n#include <linux/delay.h>"
replace_once(AW88261, OLD_AW_INC, NEW_AW_INC, "aw88261.c include gpio/consumer + delay")

OLD_AW_PROBE = "\taw88261->regmap = devm_regmap_init_i2c(i2c, &aw88261_remap_config);\n"
NEW_AW_PROBE = """\t{
\t\tstruct gpio_desc *reset;

\t\treset = devm_gpiod_get_optional(&i2c->dev, "reset", GPIOD_OUT_HIGH);
\t\tif (IS_ERR(reset))
\t\t\treturn dev_err_probe(&i2c->dev, PTR_ERR(reset), "failed to get reset gpio\\n");
\t\tif (reset) {
\t\t\tmsleep(10);
\t\t\tgpiod_set_value_cansleep(reset, 0);
\t\t\tmsleep(10);
\t\t}
\t}

\taw88261->regmap = devm_regmap_init_i2c(i2c, &aw88261_remap_config);
"""
replace_once(AW88261, OLD_AW_PROBE, NEW_AW_PROBE, "aw88261.c reset gpio pulse before regmap init")


# --- fix43: aw88261 driver also accepts Awinic PID 0x2329 (our Y70 amps) ---
OLD_AW_ID = """\tif (chip_id != AW88261_CHIP_ID) {
\t\tdev_err(&i2c->dev, "unsupported device id = %x", chip_id);
\t\treturn -ENXIO;
\t}
"""
NEW_AW_ID = """\tif (chip_id != AW88261_CHIP_ID && chip_id != 0x2329) {
\t\tdev_err(&i2c->dev, "unsupported device id = %x", chip_id);
\t\treturn -ENXIO;
\t}
"""
replace_once(AW88261, OLD_AW_ID, NEW_AW_ID, "aw88261.c accept PID 0x2329")

OLD_AW_CID = "\taw_dev->chip_id = AW88261_CHIP_ID;\n"
NEW_AW_CID = "\taw_dev->chip_id = chip_id;\n"
replace_once(AW88261, OLD_AW_CID, NEW_AW_CID, "aw88261.c chip_id from read chip id")


# --- fix58: aw88461 driver support for Y70 Awinic PID 0x2329 + stock ACF regs ---
AW88461 = ROOT / "sound/soc/codecs/aw88461.c"
replace_once(
    AW88461,
    """\tret = regmap_read_poll_timeout(map, AW88461_SYSST, status,
\t\t\t\t       (status & AW88461_PLL_LOCK) == AW88461_PLL_LOCK ||
\t\t\t\t       !aw88461_active(amp),
\t\t\t\t       2000, 100000);
\tif (ret) {
\t\tdev_err(amp->aw_dev.dev, "PLL lock failed: %d, status %#x\\n", ret, status);
\t\tgoto stop;
\t}""",
    """\tret = regmap_read_poll_timeout(map, AW88461_SYSST, status,
\t\t\t\t       (status & AW88461_PLL_LOCK) == AW88461_PLL_LOCK ||
\t\t\t\t       !aw88461_active(amp),
\t\t\t\t       2000, 100000);
\tif (ret) {
\t\tdev_err(amp->aw_dev.dev, "PLL lock failed: %d, status %#x\\n", ret, status);
\t\taw88461_stop(amp);
\t\treturn ret;
\t}""",
    "aw88461.c non-latching stop on transient PLL timeout",
)
replace_once(
    AW88461,
    """\tret = regmap_read_poll_timeout(map, AW88461_SYSST, status,
\t\t\t\t       (status & ready) == ready || !aw88461_active(amp),
\t\t\t\t       2000, 20000);
\tif (ret) {
\t\tdev_err(amp->aw_dev.dev, "amplifier ready failed: %d, status %#x\\n", ret, status);
\t\tgoto stop;
\t}""",
    """\tret = regmap_read_poll_timeout(map, AW88461_SYSST, status,
\t\t\t\t       (status & ready) == ready || !aw88461_active(amp),
\t\t\t\t       2000, 50000);
\tif (ret) {
\t\tdev_err(amp->aw_dev.dev, "amplifier ready failed: %d, status %#x\\n", ret, status);
\t\taw88461_stop(amp);
\t\treturn ret;
\t}""",
    "aw88461.c 50ms ready timeout + non-latching stop",
)
replace_once(
    AW88461,
    """\t\tif (!((address >= 3 && address <= 0x1f) ||
\t\t      (address >= 0x30 && address <= 0x38) ||
\t\t      (address >= 0x3a && address <= 0x3f) ||
\t\t      (address >= 0x50 && address <= 0x6d)))""",
    """\t\tif (!((address >= 3 && address <= 0x20) ||
\t\t      (address >= 0x30 && address <= 0x38) ||
\t\t      (address >= 0x3a && address <= 0x3f) ||
\t\t      (address >= 0x50 && address <= 0x71)))""",
    "aw88461.c allow PID 0x2329 ACF regs 0x20 and 0x6e..0x71",
)
replace_once(
    AW88461,
    """\tusleep_range(1000, 1200);
\tgpiod_set_value_cansleep(amp->reset, 0);
\tusleep_range(2000, 2500);
\tret = regmap_read(amp->aw_dev.regmap, AW88461_ID, &id);
\tif (ret)
\t\treturn ret;
\tif (id != AW88461_CHIP_ID)
\t\treturn dev_err_probe(&client->dev, -ENODEV, "unexpected chip ID %#x\\n", id);""",
    """\tusleep_range(2000, 2500);
\tgpiod_set_value_cansleep(amp->reset, 0);
\tusleep_range(5000, 6000);
\tret = regmap_read(amp->aw_dev.regmap, AW88461_ID, &id);
\tif (ret)
\t\treturn ret;
\tif (id != AW88461_CHIP_ID && id != 0x2329)
\t\treturn dev_err_probe(&client->dev, -ENODEV, "unexpected chip ID %#x\\n", id);
\tamp->aw_dev.chip_id = id;""",
    "aw88461.c accept PID 0x2329 and propagate chip_id for ACF load",
)


# --- fix47: Port Motorola Goodix THP driver (/dev/thp + /dev/input_agent + failsafe) ---
THP_H = GOODIX_THP_DIR / "goodix_thp.h"
THP_SPI_C = GOODIX_THP_DIR / "goodix_thp_spi.c"
THP_C = GOODIX_THP_DIR / "goodix_thp.c"

(GOODIX_THP_DIR / "Kconfig").write_text("""# SPDX-License-Identifier: GPL-2.0-only
config TOUCHSCREEN_GOODIX_THP
\ttristate "Goodix THP (Touch Host Processing) SPI touchscreen"
\tdepends on SPI_MASTER
\tdepends on DRM || !DRM
\thelp
\t  Goodix GT9916K THP driver exposing /dev/thp and /dev/input_agent
\t  for stock odm_tsc + libgdix_tsc.so with kernel fallback solver.
""", encoding="utf-8")

(GOODIX_THP_DIR / "Makefile").write_text("""# SPDX-License-Identifier: GPL-2.0-only
obj-$(CONFIG_TOUCHSCREEN_GOODIX_THP) += goodix_thp_drv.o
goodix_thp_drv-y := goodix_thp_spi.o goodix_thp.o
""", encoding="utf-8")

(GOODIX_THP_DIR / "goodix_thp_fb.h").write_text("""// SPDX-License-Identifier: GPL-2.0-only
#ifndef _GOODIX_THP_FB_H_
#define _GOODIX_THP_FB_H_

#define GOODIX_FB_DRV           17
#define GOODIX_FB_SEN           38
#define GOODIX_FB_MUT_N         (GOODIX_FB_DRV * GOODIX_FB_SEN)
#define GOODIX_FB_MUT_W0        10
#define GOODIX_FB_TX_W0         659
#define GOODIX_FB_RX_W0         676
#define GOODIX_FB_READ_WORDS    (GOODIX_FB_RX_W0 + GOODIX_FB_SEN)
#define GOODIX_FB_READ_BYTES    (GOODIX_FB_READ_WORDS * 2)
#define GOODIX_FB_FRAME_LEN     1872
#define GOODIX_FB_CAL_SKIP      12
#define GOODIX_FB_CAL_FRAMES    9
#define GOODIX_FB_MAX_SLOTS     5
#define GOODIX_FB_WEIGHT_FLOOR  16
#define GOODIX_FB_TAP_LOCK_SQ   (14 * 14)
#define GOODIX_FB_MISS_REL      2
#define GOODIX_FB_REBOUND_NS    (15LL * NSEC_PER_MSEC)
#define GOODIX_FB_REBOUND_SQ    (120 * 120)
#define REPORT_RATE_CMD_360HZ   0x9D02
#define REPORT_RATE_CMD_130HZ   0x9D03

struct goodix_fb_state {
\tbool ready, calibrated;
\tint cal_skip, cal_count, bad_frames, shift_frames, quiet_frames, up_cnt;
\tu16 last_fc;
\tu8 *raw_buf;
\ts16 *diff, *cal_mut, *cal_tx, *cal_rx;
\ts32 *base_mut, *base_tx, *base_rx;
\tstruct { bool active, dragging; int x, y, down_x, down_y, maj, peak_v, max_peak, miss; } slots[GOODIX_FB_MAX_SLOTS];
\tstruct { ktime_t ts; int x, y; } recent_ups[GOODIX_FB_MAX_SLOTS];
\tstruct { int v, r, c; } peaks[32];
};

static void goodix_fb_sort_s16(s16 *arr, int n)
{
\tint i, j;

\tfor (i = 1; i < n; i++) {
\t\ts16 key = arr[i];

\t\tfor (j = i - 1; j >= 0 && arr[j] > key; j--)
\t\t\tarr[j + 1] = arr[j];
\t\tarr[j + 1] = key;
\t}
}

static void goodix_thp_fb_recal(struct goodix_thp_core *cd)
{
\tif (!cd->fb)
\t\treturn;
\tmemset(cd->fb->slots, 0, sizeof(cd->fb->slots));
\tcd->fb->up_cnt = 0;
\tif (cd->input_dev)
\t\tgoodix_thp_force_release_all(cd);
\tcd->fb->calibrated = false;
\tcd->fb->cal_skip = 0;
\tcd->fb->cal_count = 0;
\tcd->fb->bad_frames = 0;
\tcd->fb->shift_frames = 0;
\tcd->fb->quiet_frames = 0;
\tcd->fb->last_fc = 0xffff;
}

static int goodix_thp_fb_init(struct goodix_thp_core *cd)
{
\tstruct goodix_thp_board_data *bd = &cd->ts_dev->board_data;
\tstruct device *dev = &cd->pdev->dev;
\tstruct goodix_fb_state *fb;

\tif (bd->fb_drv_num != GOODIX_FB_DRV || bd->fb_sen_num != GOODIX_FB_SEN ||
\t    bd->fb_frame_addr < 0x10000)
\t\treturn 0;

\tfb = devm_kzalloc(dev, sizeof(*fb), GFP_KERNEL);
\tif (!fb)
\t\treturn -ENOMEM;
\tfb->raw_buf = devm_kzalloc(dev, GOODIX_FB_READ_BYTES, GFP_KERNEL);
\tfb->diff = devm_kcalloc(dev, GOODIX_FB_MUT_N, sizeof(s16), GFP_KERNEL);
\tfb->base_mut = devm_kcalloc(dev, GOODIX_FB_MUT_N, sizeof(s32), GFP_KERNEL);
\tfb->base_tx = devm_kcalloc(dev, GOODIX_FB_DRV, sizeof(s32), GFP_KERNEL);
\tfb->base_rx = devm_kcalloc(dev, GOODIX_FB_SEN, sizeof(s32), GFP_KERNEL);
\tfb->cal_mut = devm_kcalloc(dev, GOODIX_FB_CAL_FRAMES * GOODIX_FB_MUT_N, sizeof(s16), GFP_KERNEL);
\tfb->cal_tx = devm_kcalloc(dev, GOODIX_FB_CAL_FRAMES * GOODIX_FB_DRV, sizeof(s16), GFP_KERNEL);
\tfb->cal_rx = devm_kcalloc(dev, GOODIX_FB_CAL_FRAMES * GOODIX_FB_SEN, sizeof(s16), GFP_KERNEL);
\tif (!fb->raw_buf || !fb->diff || !fb->base_mut || !fb->base_tx ||
\t    !fb->base_rx || !fb->cal_mut || !fb->cal_tx || !fb->cal_rx)
\t\treturn -ENOMEM;

\tfb->ready = true;
\tcd->fb = fb;
\tgoodix_thp_fb_recal(cd);
\tts_info(cd->ts_dev->dev, "GT9916K zero-brick fallback ready (frame=0x%x)", bd->fb_frame_addr);
\treturn 0;
}

static void goodix_thp_fb_handle_irq(struct goodix_thp_core *cd)
{
\tstruct thp_ts_device *ts_dev = cd->ts_dev;
\tstruct goodix_thp_board_data *bd = &ts_dev->board_data;
\tstruct goodix_fb_state *fb = cd->fb;
\tstruct { int px, py, maj, peak_v, pr, pc; } pts[GOODIX_FB_MAX_SLOTS];
\tint tx_rise[GOODIX_FB_DRV], rx_rise[GOODIX_FB_SEN];
\tbool used_pts[GOODIX_FB_MAX_SLOTS] = { false };
\tu8 *buf;
\tu16 fc, flen;
\tint i, r, c, nr, nc, k, si, j, max_d = -32768, neg_c = 0, pos_c = 0;
\tint active_cnt = 0, peak_cnt = 0, pt_cnt = 0, down_cnt = 0, th_scan;
\tint out_max_x = bd->panel_max_x ? (int)bd->panel_max_x - 1 : 23039;
\tint out_max_y = bd->panel_max_y ? (int)bd->panel_max_y - 1 : 50687;
\tktime_t now;

\tif (!fb || !fb->ready || !bd->fb_frame_addr)
\t\treturn;
\tbuf = fb->raw_buf;
\tif (ts_dev->hw_ops->read(ts_dev, bd->fb_frame_addr, buf, GOODIX_FB_READ_BYTES) < 0)
\t\treturn;
\tfc = get_unaligned_le16(&buf[4]);
\tflen = get_unaligned_le16(&buf[6]);
\tif (flen != GOODIX_FB_FRAME_LEN) {
\t\tif (++fb->bad_frames >= 40) {
\t\t\tgoodix_thp_fb_recal(cd);
\t\t\tts_dev->hw_ops->reset(ts_dev, 80);
\t\t}
\t\treturn;
\t}
\tfb->bad_frames = 0;
\tif (fc == fb->last_fc)
\t\treturn;
\tfb->last_fc = fc;

\tif (!fb->calibrated) {
\t\tif (fb->cal_skip < GOODIX_FB_CAL_SKIP) {
\t\t\tfb->cal_skip++;
\t\t\treturn;
\t\t}
\t\tk = fb->cal_count++;
\t\tfor (i = 0; i < GOODIX_FB_MUT_N; i++)
\t\t\tfb->cal_mut[i * GOODIX_FB_CAL_FRAMES + k] = (s16)get_unaligned_le16(&buf[(GOODIX_FB_MUT_W0 + i) * 2]);
\t\tfor (i = 0; i < GOODIX_FB_DRV; i++)
\t\t\tfb->cal_tx[i * GOODIX_FB_CAL_FRAMES + k] = (s16)get_unaligned_le16(&buf[(GOODIX_FB_TX_W0 + i) * 2]);
\t\tfor (i = 0; i < GOODIX_FB_SEN; i++)
\t\t\tfb->cal_rx[i * GOODIX_FB_CAL_FRAMES + k] = (s16)get_unaligned_le16(&buf[(GOODIX_FB_RX_W0 + i) * 2]);
\t\tif (fb->cal_count < GOODIX_FB_CAL_FRAMES)
\t\t\treturn;
\t\tfor (i = 0; i < GOODIX_FB_MUT_N; i++) {
\t\t\tgoodix_fb_sort_s16(&fb->cal_mut[i * GOODIX_FB_CAL_FRAMES], GOODIX_FB_CAL_FRAMES);
\t\t\tfb->base_mut[i] = (s32)fb->cal_mut[i * GOODIX_FB_CAL_FRAMES + 6] << 8;
\t\t}
\t\tfor (i = 0; i < GOODIX_FB_DRV; i++) {
\t\t\tgoodix_fb_sort_s16(&fb->cal_tx[i * GOODIX_FB_CAL_FRAMES], GOODIX_FB_CAL_FRAMES);
\t\t\tfb->base_tx[i] = (s32)fb->cal_tx[i * GOODIX_FB_CAL_FRAMES + 3] << 8;
\t\t}
\t\tfor (i = 0; i < GOODIX_FB_SEN; i++) {
\t\t\tgoodix_fb_sort_s16(&fb->cal_rx[i * GOODIX_FB_CAL_FRAMES], GOODIX_FB_CAL_FRAMES);
\t\t\tfb->base_rx[i] = (s32)fb->cal_rx[i * GOODIX_FB_CAL_FRAMES + 3] << 8;
\t\t}
\t\tfb->calibrated = true;
\t\tts_info(ts_dev->dev, "fallback baseline calibrated");
\t\treturn;
\t}

\tfor (i = 0; i < GOODIX_FB_MUT_N; i++) {
\t\ts16 cur = (s16)get_unaligned_le16(&buf[(GOODIX_FB_MUT_W0 + i) * 2]);
\t\tint d = (fb->base_mut[i] >> 8) - cur;

\t\tfb->diff[i] = (s16)clamp_t(int, d, -32768, 32767);
\t\tif (d > max_d)
\t\t\tmax_d = d;
\t\tif (d < -25)
\t\t\tneg_c++;
\t\telse if (d > 25)
\t\t\tpos_c++;
\t}
\tif (neg_c > 320 || pos_c > 320) {
\t\tif (++fb->shift_frames >= 8) {
\t\t\tgoodix_thp_fb_recal(cd);
\t\t\treturn;
\t\t}
\t} else {
\t\tfb->shift_frames = 0;
\t}
\tfor (i = 0; i < GOODIX_FB_DRV; i++)
\t\ttx_rise[i] = (s16)get_unaligned_le16(&buf[(GOODIX_FB_TX_W0 + i) * 2]) - (fb->base_tx[i] >> 8);
\tfor (i = 0; i < GOODIX_FB_SEN; i++)
\t\trx_rise[i] = (s16)get_unaligned_le16(&buf[(GOODIX_FB_RX_W0 + i) * 2]) - (fb->base_rx[i] >> 8);

\tfor (si = 0; si < GOODIX_FB_MAX_SLOTS; si++)
\t\tif (fb->slots[si].active)
\t\t\tactive_cnt++;
\tth_scan = active_cnt ? 35 : 42;

\tif (max_d >= th_scan) {
\t\tfor (r = 0; r < GOODIX_FB_DRV; r++) {
\t\t\tfor (c = 0; c < GOODIX_FB_SEN; c++) {
\t\t\t\tint v = fb->diff[r * GOODIX_FB_SEN + c];
\t\t\t\tbool is_max = true;

\t\t\t\tif (v < th_scan)
\t\t\t\t\tcontinue;
\t\t\t\tfor (nr = max(0, r - 1); nr <= min(GOODIX_FB_DRV - 1, r + 1) && is_max; nr++)
\t\t\t\t\tfor (nc = max(0, c - 1); nc <= min(GOODIX_FB_SEN - 1, c + 1); nc++)
\t\t\t\t\t\tif ((nr != r || nc != c) &&
\t\t\t\t\t\t    (fb->diff[nr * GOODIX_FB_SEN + nc] > v ||
\t\t\t\t\t\t     (fb->diff[nr * GOODIX_FB_SEN + nc] == v && (nr < r || (nr == r && nc < c))))) {
\t\t\t\t\t\t\tis_max = false;
\t\t\t\t\t\t\tbreak;
\t\t\t\t\t\t}
\t\t\t\tif (is_max && peak_cnt < 32) {
\t\t\t\t\tfb->peaks[peak_cnt].v = v;
\t\t\t\t\tfb->peaks[peak_cnt].r = r;
\t\t\t\t\tfb->peaks[peak_cnt].c = c;
\t\t\t\t\tpeak_cnt++;
\t\t\t\t}
\t\t\t}
\t\t}
\t\tfor (i = 0; i < peak_cnt - 1; i++)
\t\t\tfor (j = i + 1; j < peak_cnt; j++)
\t\t\t\tif (fb->peaks[j].v > fb->peaks[i].v)
\t\t\t\t\tswap(fb->peaks[i], fb->peaks[j]);

\t\tfor (k = 0; k < peak_cnt && pt_cnt < GOODIX_FB_MAX_SLOTS; k++) {
\t\t\tint v = fb->peaks[k].v, pr = fb->peaks[k].r, pc = fb->peaks[k].c;
\t\t\ts64 sum9 = 0, wsum = 0, rsum = 0, csum = 0;
\t\t\tint px, py, cells = 0, tx_loc = -32768, rx_loc = -32768;
\t\t\tbool merged = false;
\t\t\tbool is_edge = (pr == 0 || pr == GOODIX_FB_DRV - 1 || pc == 0 || pc >= GOODIX_FB_SEN - 2);

\t\t\tfor (j = 0; j < pt_cnt; j++)
\t\t\t\tif (abs(pr - pts[j].pr) <= 2 && abs(pc - pts[j].pc) <= 2)
\t\t\t\t\tmerged = true;
\t\t\tif (merged)
\t\t\t\tcontinue;
\t\t\tfor (nr = max(0, pr - 1); nr <= min(GOODIX_FB_DRV - 1, pr + 1); nr++) {
\t\t\t\tfor (nc = max(0, pc - 1); nc <= min(GOODIX_FB_SEN - 1, pc + 1); nc++) {
\t\t\t\t\tint dv = fb->diff[nr * GOODIX_FB_SEN + nc];

\t\t\t\t\tcells++;
\t\t\t\t\tif (dv > 0)
\t\t\t\t\t\tsum9 += dv;
\t\t\t\t\tif (dv > GOODIX_FB_WEIGHT_FLOOR) {
\t\t\t\t\t\tu32 d0 = (u32)(dv - GOODIX_FB_WEIGHT_FLOOR);
\t\t\t\t\t\ts64 w = (s64)d0 * (s64)int_sqrt(d0 << 4);

\t\t\t\t\t\twsum += w;
\t\t\t\t\t\trsum += (s64)nr * w;
\t\t\t\t\t\tcsum += (s64)nc * w;
\t\t\t\t\t}
\t\t\t\t}
\t\t\t}
\t\t\tif (wsum <= 0)
\t\t\t\tcontinue;
\t\t\tif (cells > 0 && cells < 9)
\t\t\t\tsum9 = sum9 * 9 / cells;
\t\t\tfor (nr = max(0, pr - 2); nr <= min(GOODIX_FB_DRV - 1, pr + 2); nr++)
\t\t\t\tif (tx_rise[nr] > tx_loc)
\t\t\t\t\ttx_loc = tx_rise[nr];
\t\t\tfor (nc = max(0, pc - 2); nc <= min(GOODIX_FB_SEN - 1, pc + 2); nc++)
\t\t\t\tif (rx_rise[nc] > rx_loc)
\t\t\t\t\trx_loc = rx_rise[nc];
\t\t\tif (!((v >= 55 && sum9 >= 130 && (tx_loc >= 22 || rx_loc >= 22)) ||
\t\t\t      (is_edge && v >= 36 && sum9 >= 85 && (tx_loc >= 12 || rx_loc >= 12))))
\t\t\t\tcontinue;
\t\t\tpx = clamp_t(int, (int)div64_s64(2 * rsum * 1439LL + (s64)(GOODIX_FB_DRV - 1) * wsum,
\t\t\t\t\t\t\t 2LL * (GOODIX_FB_DRV - 1) * wsum), 0, 1439);
\t\t\tpy = clamp_t(int, (int)div64_s64(2 * csum * 3167LL + (s64)(GOODIX_FB_SEN - 1) * wsum,
\t\t\t\t\t\t\t 2LL * (GOODIX_FB_SEN - 1) * wsum), 0, 3167);
\t\t\tpts[pt_cnt].px = px;
\t\t\tpts[pt_cnt].py = py;
\t\t\tpts[pt_cnt].maj = clamp_t(int, v / 3, 10, 255);
\t\t\tpts[pt_cnt].peak_v = v;
\t\t\tpts[pt_cnt].pr = pr;
\t\t\tpts[pt_cnt].pc = pc;
\t\t\tpt_cnt++;
\t\t}
\t}

\tif (!pt_cnt && !active_cnt) {
\t\tif (fb->quiet_frames < 1000)
\t\t\tfb->quiet_frames++;
\t\tfor (i = 0; i < GOODIX_FB_MUT_N; i++) {
\t\t\ts16 cur = (s16)get_unaligned_le16(&buf[(GOODIX_FB_MUT_W0 + i) * 2]);
\t\t\ts32 delta = ((s32)cur << 8) - fb->base_mut[i];
\t\t\tint d = fb->diff[i];

\t\t\tif (d < -12)
\t\t\t\tfb->base_mut[i] += delta >> 4;
\t\t\telse if (d < 35)
\t\t\t\tfb->base_mut[i] += delta >> 7;
\t\t\telse if (fb->quiet_frames >= 45)
\t\t\t\tfb->base_mut[i] += delta >> 6;
\t\t}
\t} else {
\t\tfb->quiet_frames = 0;
\t}

\tnow = ktime_get();
\tfor (k = 0, i = 0; i < fb->up_cnt; i++)
\t\tif (ktime_to_ns(ktime_sub(now, fb->recent_ups[i].ts)) < GOODIX_FB_REBOUND_NS)
\t\t\tfb->recent_ups[k++] = fb->recent_ups[i];
\tfb->up_cnt = k;

\tfor (si = 0; si < GOODIX_FB_MAX_SLOTS; si++) {
\t\tint best_j = -1;
\t\ts64 best_dsq;

\t\tif (!fb->slots[si].active)
\t\t\tcontinue;
\t\tbest_dsq = fb->slots[si].dragging ? (220LL * 220LL) : (120LL * 120LL);
\t\tfor (j = 0; j < pt_cnt; j++) {
\t\t\ts64 dx, dy, dsq;

\t\t\tif (used_pts[j])
\t\t\t\tcontinue;
\t\t\tdx = pts[j].px - fb->slots[si].x;
\t\t\tdy = pts[j].py - fb->slots[si].y;
\t\t\tdsq = dx * dx + dy * dy;
\t\t\tif (dsq < best_dsq) {
\t\t\t\tbest_dsq = dsq;
\t\t\t\tbest_j = j;
\t\t\t}
\t\t}
\t\tif (best_j >= 0) {
\t\t\tint px = pts[best_j].px, py = pts[best_j].py, pv = pts[best_j].peak_v;

\t\t\tused_pts[best_j] = true;
\t\t\tif (pv > fb->slots[si].max_peak)
\t\t\t\tfb->slots[si].max_peak = pv;
\t\t\tfb->slots[si].peak_v = pv;
\t\t\tif (!fb->slots[si].dragging) {
\t\t\t\ts64 dx = px - fb->slots[si].down_x, dy = py - fb->slots[si].down_y;

\t\t\t\tif (dx * dx + dy * dy < GOODIX_FB_TAP_LOCK_SQ) {
\t\t\t\t\tpx = fb->slots[si].down_x;
\t\t\t\t\tpy = fb->slots[si].down_y;
\t\t\t\t} else {
\t\t\t\t\tfb->slots[si].dragging = true;
\t\t\t\t}
\t\t\t}
\t\t\tfb->slots[si].x = px;
\t\t\tfb->slots[si].y = py;
\t\t\tfb->slots[si].maj = pts[best_j].maj;
\t\t\tfb->slots[si].miss = 0;
\t\t} else if (++fb->slots[si].miss >= GOODIX_FB_MISS_REL) {
\t\t\tif (fb->up_cnt < GOODIX_FB_MAX_SLOTS) {
\t\t\t\tfb->recent_ups[fb->up_cnt].ts = now;
\t\t\t\tfb->recent_ups[fb->up_cnt].x = fb->slots[si].x;
\t\t\t\tfb->recent_ups[fb->up_cnt].y = fb->slots[si].y;
\t\t\t\tfb->up_cnt++;
\t\t\t}
\t\t\tfb->slots[si].active = false;
\t\t}
\t}

\tfor (j = 0; j < pt_cnt; j++) {
\t\tbool rebound = false;

\t\tif (used_pts[j])
\t\t\tcontinue;
\t\tif (pts[j].peak_v < 220) {
\t\t\tfor (i = 0; i < fb->up_cnt; i++) {
\t\t\t\ts64 dx = pts[j].px - fb->recent_ups[i].x, dy = pts[j].py - fb->recent_ups[i].y;

\t\t\t\tif (dx * dx + dy * dy < GOODIX_FB_REBOUND_SQ)
\t\t\t\t\trebound = true;
\t\t\t}
\t\t}
\t\tif (rebound)
\t\t\tcontinue;
\t\tfor (si = 0; si < GOODIX_FB_MAX_SLOTS; si++) {
\t\t\tif (!fb->slots[si].active) {
\t\t\t\tfb->slots[si].active = true;
\t\t\t\tfb->slots[si].x = fb->slots[si].down_x = pts[j].px;
\t\t\t\tfb->slots[si].y = fb->slots[si].down_y = pts[j].py;
\t\t\t\tfb->slots[si].maj = pts[j].maj;
\t\t\t\tfb->slots[si].peak_v = fb->slots[si].max_peak = pts[j].peak_v;
\t\t\t\tfb->slots[si].dragging = false;
\t\t\t\tfb->slots[si].miss = 0;
\t\t\t\tbreak;
\t\t\t}
\t\t}
\t}

\tfor (si = 0; si < GOODIX_FB_MAX_SLOTS; si++) {
\t\tinput_mt_slot(cd->input_dev, si);
\t\tif (fb->slots[si].active) {
\t\t\tint ox = (int)div64_s64((s64)fb->slots[si].x * out_max_x + 719, 1439);
\t\t\tint oy = (int)div64_s64((s64)fb->slots[si].y * out_max_y + 1583, 3167);

\t\t\tinput_mt_report_slot_state(cd->input_dev, MT_TOOL_FINGER, true);
\t\t\tinput_report_abs(cd->input_dev, ABS_MT_POSITION_X, clamp_t(int, ox, 0, out_max_x));
\t\t\tinput_report_abs(cd->input_dev, ABS_MT_POSITION_Y, clamp_t(int, oy, 0, out_max_y));
\t\t\tinput_report_abs(cd->input_dev, ABS_MT_TOUCH_MAJOR, fb->slots[si].maj);
\t\t\tdown_cnt++;
\t\t} else {
\t\t\tinput_mt_report_slot_state(cd->input_dev, MT_TOOL_FINGER, false);
\t\t}
\t}
\tinput_report_key(cd->input_dev, BTN_TOUCH, down_cnt > 0);
\tinput_report_key(cd->input_dev, BTN_TOOL_FINGER, down_cnt > 0);
\tinput_sync(cd->input_dev);
}

static void goodix_thp_post_resume_360hz(struct work_struct *work)
{
\tstruct delayed_work *dwork = to_delayed_work(work);
\tstruct goodix_thp_core *cd = container_of(dwork, struct goodix_thp_core, post_resume_work);
\tu8 val[3];

\tif (atomic_read(&cd->thp_opened) <= 0 || cd->suspended || !cd->target_report_rate)
\t\treturn;
\tval[0] = NOTIFY_TYPE_SWITCH_REPORT_RATE;
\tval[1] = (cd->target_report_rate >> 8) & 0xFF;
\tval[2] = cd->target_report_rate & 0xFF;
\tput_frame_list(cd, REQUEST_TYPE_NOTIFY, val, sizeof(val));
\tts_info(cd->ts_dev->dev, "requested report rate cmd 0x%04x via odm_tsc", cd->target_report_rate);
}

#endif
""", encoding="utf-8")

# Patch goodix_thp.h
replace_once(
    THP_H,
    """#ifdef CONFIG_OF
#include <linux/of_gpio.h>
#include <linux/regulator/consumer.h>
#endif
#if IS_ENABLED(CONFIG_DRM_MEDIATEK)
#include "mtk_disp_notify.h"
#elif IS_ENABLED(CONFIG_FB)
#include <linux/notifier.h>
#include <linux/fb.h>
#endif""",
    """#include <linux/atomic.h>
#include <linux/bitops.h>
#include <linux/cpumask.h>
#include <linux/gfp.h>
#include <linux/gpio/consumer.h>
#include <linux/math.h>
#include <linux/math64.h>
#include <linux/mm.h>
#include <linux/of.h>
#include <linux/pm_wakeup.h>
#include <linux/regulator/consumer.h>
#include <linux/sched.h>
#include <linux/sysfs.h>
#include <linux/unaligned.h>
#include <drm/drm_panel.h>""",
    "goodix_thp.h Linux 7.3 headers",
)
replace_once(
    THP_H,
    "        unsigned int reset_gpio;\n        unsigned int irq_gpio;",
    "        struct gpio_desc *reset_gpiod;\n        u32 fb_frame_addr;\n        u32 fb_cmd_addr;\n        u8 fb_drv_num;\n        u8 fb_sen_num;\n        unsigned int reset_gpio;\n        unsigned int irq_gpio;",
    "goodix_thp.h reset_gpiod + fallback ic_info",
)
replace_once(
    THP_H,
    """#if IS_ENABLED(CONFIG_FB) || IS_ENABLED(CONFIG_DRM_MEDIATEK)
        struct notifier_block pm_notif;
#endif""",
    """        struct drm_panel_follower panel_follower;
        bool panel_follower_added;
        atomic_t thp_opened;
        bool fallback_active;
        u16 target_report_rate;
        struct goodix_fb_state *fb;""",
    "goodix_thp.h panel_follower + fallback state",
)
replace_once(
    THP_H,
    "void goodix_ts_mmi_post_resume(struct work_struct *work);\n",
    "",
    "goodix_thp.h drop unused goodix_ts_mmi_post_resume prototype",
)

# Patch goodix_thp_spi.c
replace_once(THP_SPI_C, '#include <linux/mmi_device.h>\n', '', "goodix_thp_spi.c drop mmi_device.h")
replace_once(THP_SPI_C, '#include "goodix_thp.h"\n', '#include "goodix_thp.h"\n#include <linux/string.h>\n', "goodix_thp_spi.c add linux/string.h (strncpy)")
# Linux 7.3 dropped strncpy(); use strscpy for array destinations and memcpy where a fixed length is copied
for _old, _new, _label in [
    ("strncpy(board_data->avdd_name,\n                                name_tmp, sizeof(board_data->avdd_name));",
     "strscpy(board_data->avdd_name, name_tmp);",
     "goodix_thp_spi.c avdd_name strscpy"),
    ("strncpy(board_data->iovdd_name,\n                                name_tmp, sizeof(board_data->iovdd_name));",
     "strscpy(board_data->iovdd_name, name_tmp);",
     "goodix_thp_spi.c iovdd_name strscpy"),
    ('strncpy(custom_info, "H018AM2900", len);',
     'strscpy(custom_info, "H018AM2900");',
     "goodix_thp_spi.c custom_info strscpy"),
    ("strncpy(buf, custom_info, len);",
     "memcpy(buf, custom_info, len);",
     "goodix_thp_spi.c custom info buf memcpy"),
]:
    replace_once(THP_SPI_C, _old, _new, _label)
replace_once(
    THP_SPI_C,
    "u32 checksum16_u32(const u8 *data, int size)",
    "static __maybe_unused u32 checksum16_u32(const u8 *data, int size)",
    "goodix_thp_spi.c mark checksum16_u32 static __maybe_unused",
)
replace_once(
    THP_SPI_C,
    """        /* get gpio property*/
        r = of_get_named_gpio(node, "goodix,reset-gpio", 0);
        if (r < 0) {
                ts_err(dev, "invalid reset-gpio in dt: %d", r);
                return -EINVAL;
        }
        ts_info(dev, "get reset-gpio[%d] from dt", r);
        board_data->reset_gpio = r;

        r = of_get_named_gpio(node, "goodix,irq-gpio", 0);
        if (r < 0) {
                ts_err(dev, "invalid irq-gpio in dt: %d", r);
                return -EINVAL;
        }
        ts_info(dev, "get irq-gpio[%d] from dt", r);
        board_data->irq_gpio = r;""",
    """        board_data->irq = ts_dev->spi_dev->irq;
        if (board_data->irq <= 0) {
                ts_err(dev, "missing SPI interrupt in dt: %d", board_data->irq);
                return -EINVAL;
        }
        ts_info(dev, "get spi irq[%d] from dt", board_data->irq);""",
    "goodix_thp_spi.c use spi->irq",
)
replace_once(
    THP_SPI_C,
    """        r = of_get_named_gpio(node, "goodix,iovdd-gpio", 0);
        if (r < 0) {
            ts_info(dev, "can't find iovdd-gpio, use other power supply");
            board_data->iovdd_gpio = 0;
        } else {
            ts_info(dev, "get iovdd-gpio[%d] from dt", r);
            board_data->iovdd_gpio = r;
        }

        r = of_get_named_gpio(node, "goodix,avdd-gpio", 0);
        if (r < 0) {
            ts_info(dev, "can't find avdd-gpio, use other power supply");
            board_data->avdd_gpio = 0;
        } else {
            ts_info(dev, "get avdd-gpio[%d] from dt", r);
            board_data->avdd_gpio = r;
        }""",
    "        board_data->iovdd_gpio = 0;\n        board_data->avdd_gpio = 0;",
    "goodix_thp_spi.c drop legacy iovdd/avdd gpios",
)
replace_once(
    THP_SPI_C,
    """        struct platform_device *pdev = spi_get_drvdata(spi);
        struct goodix_thp_core *core_data = platform_get_drvdata(pdev);

        if (core_data->pm_suspend) {""",
    """        struct platform_device *pdev = spi_get_drvdata(spi);
        struct goodix_thp_core *core_data = pdev ? platform_get_drvdata(pdev) : NULL;

        if (core_data && core_data->pm_suspend) {""",
    "goodix_thp_spi.c guard pdev in spi_write",
)
replace_once(
    THP_SPI_C,
    "        int retry = 3;\n        u8 tx_buf[5] = {0};",
    "        int retry = 5;\n        u8 tx_buf[5] = {0};",
    "goodix_thp_spi.c increase SPI confirm retries to 5",
)
replace_once(
    THP_SPI_C,
    """        /* get ic version */
        goodix_thp_get_ic_version(tdev);""",
    """        /* get ic version + parse GT9916K IC info at 0x10070 for fallback solver */
        goodix_thp_get_ic_version(tdev);
        if (tdev->board_data.chip_type == CHIP_TYPE_9916) {
                u8 *ic = kzalloc(1024, GFP_KERNEL);
                __le16 lraw = 0;

                if (ic && !goodix_thp_spi_read(tdev, 0x10070, (u8 *)&lraw, 2)) {
                        u16 ilen = le16_to_cpu(lraw);

                        if (ilen >= 64 && ilen < 1024 &&
                            !goodix_thp_spi_read(tdev, 0x10070, ic, ilen)) {
                                u32 csum = 0;
                                unsigned int ci;

                                for (ci = 0; ci + 2 < ilen; ci++)
                                        csum += ic[ci];
                                if ((u16)csum == get_unaligned_le16(&ic[ilen - 2])) {
                                        unsigned int off = 2 + 16 + 10;
                                        int k;

                                        tdev->board_data.fb_drv_num = ic[off];
                                        tdev->board_data.fb_sen_num = ic[off + 1];
                                        off += 4;
                                        for (k = 0; k < 5 && off < ilen; k++)
                                                off += 1 + ic[off] * 2;
                                        if (off + 28 <= ilen) {
                                                tdev->board_data.fb_cmd_addr = get_unaligned_le32(&ic[off]);
                                                tdev->board_data.fb_frame_addr = get_unaligned_le32(&ic[off + 24]);
                                                ts_info(tdev->dev, "fallback ic_info: %ux%u frame=0x%x cmd=0x%x",
                                                        tdev->board_data.fb_drv_num, tdev->board_data.fb_sen_num,
                                                        tdev->board_data.fb_frame_addr, tdev->board_data.fb_cmd_addr);
                                        }
                                }
                        }
                }
                kfree(ic);
                if (tdev->board_data.fb_drv_num != 17 || tdev->board_data.fb_sen_num != 38 ||
                    tdev->board_data.fb_frame_addr < 0x10000) {
                        tdev->board_data.fb_drv_num = 17;
                        tdev->board_data.fb_sen_num = 38;
                        tdev->board_data.fb_cmd_addr = 0x10174;
                        tdev->board_data.fb_frame_addr = 0x10400;
                        ts_info(tdev->dev, "fallback ic_info using GT9916K defaults: 17x38 frame=0x10400");
                }
        }""",
    "goodix_thp_spi.c parse GT9916K fallback ic_info",
)
replace_once(
    THP_SPI_C,
    """        gpio_direction_output(tdev->board_data.reset_gpio, 0);
        udelay(RESET_LOW_DELAY_US);
        gpio_direction_output(tdev->board_data.reset_gpio, 1);""",
    """        gpiod_set_value_cansleep(tdev->board_data.reset_gpiod, 0);
        udelay(RESET_LOW_DELAY_US);
        gpiod_set_value_cansleep(tdev->board_data.reset_gpiod, 1);""",
    "goodix_thp_spi.c use gpiod in reset",
)
replace_once(
    THP_SPI_C,
    """        if (spi->dev.of_node && !mmi_device_is_available(spi->dev.of_node)) {
            ts_err(&spi->dev, "device not supported");
            return -ENODEV;
        }""",
    "",
    "goodix_thp_spi.c drop mmi_device_is_available",
)
replace_once(
    THP_SPI_C,
    """        struct platform_device *pdev = spi_get_drvdata(spi);
        if (!pdev) {
                ts_info(dev, "Resume: No platform device");
                return 0;
        }
        struct goodix_thp_core *core_data = platform_get_drvdata(pdev);""",
    """        struct platform_device *pdev = spi_get_drvdata(spi);
        struct goodix_thp_core *core_data;

        if (!pdev)
                return 0;
        core_data = platform_get_drvdata(pdev);""",
    "goodix_thp_spi.c C90 decl in resume",
)
replace_once(
    THP_SPI_C,
    """        struct platform_device *pdev = spi_get_drvdata(spi);
        if (!pdev) {
                ts_info(dev, "Suspend: No platform device");
                return 0;
        }
        struct goodix_thp_core *core_data = platform_get_drvdata(pdev);""",
    """        struct platform_device *pdev = spi_get_drvdata(spi);
        struct goodix_thp_core *core_data;

        if (!pdev)
                return 0;
        core_data = platform_get_drvdata(pdev);""",
    "goodix_thp_spi.c C90 decl in suspend",
)
replace_once(THP_SPI_C, "                .bus = &spi_bus_type,\n", "", "goodix_thp_spi.c drop .bus")
replace_once(
    THP_SPI_C,
    """static const struct of_device_id spi_matchs[] = {
        {.compatible = "goodix_thp",},
        {},
};
#endif

static const struct spi_device_id spi_id_table[] = {
        {GOODIX_THP_DRIVER_NAME, 0},
        {},
};""",
    """static const struct of_device_id spi_matchs[] = {
        {.compatible = "goodix_thp",},
        {},
};
MODULE_DEVICE_TABLE(of, spi_matchs);
#endif

static const struct spi_device_id spi_id_table[] = {
        {GOODIX_THP_DRIVER_NAME, 0},
        {},
};
MODULE_DEVICE_TABLE(spi, spi_id_table);""",
    "goodix_thp_spi.c export OF/SPI MODULE_DEVICE_TABLE for udev autoload",
)
replace_once(
    THP_SPI_C,
    "late_initcall(goodix_thp_spi_init);",
    "module_init(goodix_thp_spi_init);",
    "goodix_thp_spi.c use module_init",
)

# Patch goodix_thp.c
replace_once(
    THP_C,
    """#include "goodix_thp_mmi.h"
#ifndef CREATE_TRACE_POINTS
#define CREATE_TRACE_POINTS
#endif
#include "trace_touch.h" """,
    """#define trace_touch_coord(x, y) do { } while (0)
static void goodix_thp_force_release_all(struct goodix_thp_core *core_data);
#include "goodix_thp_fb.h" """,
    "goodix_thp.c drop mmi/trace headers",
) if '#include "trace_touch.h" ' in THP_C.read_text(encoding="utf-8") else replace_once(
    THP_C,
    """#include "goodix_thp_mmi.h"
#ifndef CREATE_TRACE_POINTS
#define CREATE_TRACE_POINTS
#endif
#include "trace_touch.h\"""",
    """#define trace_touch_coord(x, y) do { } while (0)
static void goodix_thp_force_release_all(struct goodix_thp_core *core_data);
#include "goodix_thp_fb.h\"""",
    "goodix_thp.c drop mmi/trace headers",
)
replace_once(THP_C, '#include "goodix_thp.h"\n', '#include "goodix_thp.h"\n#include <linux/version.h>\n', "goodix_thp.c add linux/version.h (LINUX_VERSION_CODE)")
replace_once(
    THP_C,
    """static int goodix_thp_open(struct inode *inode, struct file *filp)
{
        struct goodix_thp_core *core_data =
                container_of(filp->private_data, struct goodix_thp_core, thp_misc_dev);
        struct thp_ts_device *ts_dev = core_data->ts_dev;

        ts_info(ts_dev->dev, "called");

        goodix_thp_reinit(core_data);
        return 0;
}

static int goodix_thp_release(struct inode *inode, struct file *filp)
{
        struct goodix_thp_core *core_data =
                container_of(filp->private_data, struct goodix_thp_core, thp_misc_dev);
        struct thp_ts_device *ts_dev = core_data->ts_dev;

        ts_info(ts_dev->dev, "called");
        goodix_thp_frame_wake_up(core_data);
        return 0;
}""",
    """static int goodix_thp_open(struct inode *inode, struct file *filp)
{
        struct goodix_thp_core *core_data =
                container_of(filp->private_data, struct goodix_thp_core, thp_misc_dev);
        struct thp_ts_device *ts_dev = core_data->ts_dev;

        ts_info(ts_dev->dev, "called");
        if (atomic_inc_return(&core_data->thp_opened) == 1) {
                goodix_thp_set_irq_enable(core_data, IRQ_DISABLE_FLAG);
                core_data->fallback_active = false;
                goodix_thp_force_release_all(core_data);
                goodix_thp_reset_frame_list(core_data);
                goodix_thp_reinit(core_data);
                ts_info(ts_dev->dev, "handed touch control to userspace odm_tsc");
        }
        return 0;
}

static int goodix_thp_release(struct inode *inode, struct file *filp)
{
        struct goodix_thp_core *core_data =
                container_of(filp->private_data, struct goodix_thp_core, thp_misc_dev);
        struct thp_ts_device *ts_dev = core_data->ts_dev;

        ts_info(ts_dev->dev, "called");
        goodix_thp_frame_wake_up(core_data);
        if (atomic_dec_and_test(&core_data->thp_opened)) {
                goodix_thp_set_irq_enable(core_data, IRQ_DISABLE_FLAG);
                goodix_thp_esd_on(core_data, false);
                cancel_delayed_work_sync(&core_data->post_resume_work);
                goodix_thp_force_release_all(core_data);
                if (core_data->fb && core_data->fb->ready && !core_data->suspended) {
                        if (!core_data->power_on)
                                goodix_thp_power_on(core_data);
                        else
                                ts_dev->hw_ops->reset(ts_dev, 100);
                        goodix_thp_fb_recal(core_data);
                        core_data->fallback_active = true;
                        goodix_thp_set_irq_enable(core_data, IRQ_ENABLE_FLAG);
                        ts_info(ts_dev->dev, "odm_tsc closed -> kernel fallback solver restored");
                }
        }
        return 0;
}""",
    "goodix_thp.c dual-mode handoff in open/release",
)
replace_once(
    THP_C,
    "        gpio_direction_output(ts->ts_dev->board_data.reset_gpio, !!reset);",
    "        gpiod_set_value_cansleep(ts->ts_dev->board_data.reset_gpiod, !!reset);",
    "goodix_thp.c ioctl set_reset_value gpiod",
)
replace_once(
    THP_C,
    '        sysfs_notify(cd->imports->kobj_notify, NULL, "log_trigger");',
    '        (void)cd;',
    "goodix_thp.c drop mmi sysfs_notify",
)
replace_once(
    THP_C,
    """        case SVC_CMD_HAL_INIT_FINISH:
                ts_info(ts_dev->dev, "HAL has finished");
                goodix_thp_esd_on(core_data, true);
                break;""",
    """        case SVC_CMD_HAL_INIT_FINISH:
                ts_info(ts_dev->dev, "HAL has finished -> enabling ESD + 360Hz");
                goodix_thp_esd_on(core_data, true);
                schedule_delayed_work(&core_data->post_resume_work, msecs_to_jiffies(100));
                break;""",
    "goodix_thp.c schedule 360Hz on HAL_INIT_FINISH",
)
replace_once(
    THP_C,
    "        page = virt_to_page((unsigned long)sh_mem + (vma->vm_pgoff << PAGE_SHIFT));",
    "        page = virt_to_page((u8 *)sh_mem + (vma->vm_pgoff << PAGE_SHIFT));",
    "goodix_thp.c fix virt_to_page void* cast",
)
replace_once(
    THP_C,
    """                r = regulator_set_load(core_data->avdd, 50000);
                if (r) {
                    ts_err(ts_dev->dev, "set avdd load fail");
                    return r;
                }
                r = regulator_set_voltage(core_data->avdd, 3200000, 3200000);
                if (r) {
                    ts_err(ts_dev->dev, "set avdd voltage fail");
                    return r;
                }""",
    "                /* fixed 3.2V HPM in DT */",
    "goodix_thp.c skip non-supported avdd set_load/set_voltage",
)
replace_once(
    THP_C,
    """        if (iovdd_gpio > 0) {
            gpio_direction_output(iovdd_gpio, 1);
        } else if (core_data->iovdd) {
                r = regulator_enable(core_data->iovdd);
                if (unlikely(r)) {
                        ts_err(ts_dev->dev, "Failed to enable iovdd:%d", r);
                        goto power_off;
                }
                usleep_range(3000, 3100);
        }

        if (avdd_gpio > 0) {
            gpio_direction_output(avdd_gpio, 1);
        } else if (core_data->avdd) {
                r = regulator_enable(core_data->avdd);
                if (unlikely(r)) {
                        ts_err(ts_dev->dev, "Failed to enable avdd:%d", r);
                        goto power_off;
                }
                usleep_range(15000, 15100);
        }

        if (ts_bdata->gpio_expander ) {
            /* for the expander gpio, the default sleep is not enough */
            ts_info(ts_dev->dev, "sleep 20ms for expander gpio config");
            msleep(20);
        }
        gpio_direction_output(ts_bdata->reset_gpio, 1);
        core_data->power_on = 1;
        return 0;

power_off:
        //power on fail, restore INT pin state as input pull-down
        goodix_ts_pinctrl_select_suspend(core_data);

        gpio_direction_output(ts_bdata->reset_gpio, 0);
        if (iovdd_gpio > 0) {
            gpio_direction_output(iovdd_gpio, 0);
        } else if (core_data->iovdd)
            regulator_disable(core_data->iovdd);

        if (avdd_gpio > 0) {
            gpio_direction_output(avdd_gpio, 0);
        } else if (core_data->avdd) {
            regulator_disable(core_data->avdd);
        }

        return r;
}

static void goodix_thp_power_off(struct goodix_thp_core *core_data)
{
        struct goodix_thp_board_data *ts_bdata = board_data(core_data);
        struct thp_ts_device *ts_dev = core_data->ts_dev;

        ts_info(ts_dev->dev, "Device power off");
        if (unlikely(core_data->power_on == 0)) {
                ts_info(ts_dev->dev, "device has already power off");
                return;
        }

        gpio_direction_output(ts_bdata->reset_gpio, 0);
        if (ts_bdata->iovdd_gpio > 0) {
            gpio_direction_output(ts_bdata->iovdd_gpio, 0);
        } else if (core_data->iovdd)
            regulator_disable(core_data->iovdd);

        if (ts_bdata->avdd_gpio > 0) {
            gpio_direction_output(ts_bdata->avdd_gpio, 0);
        } else if (core_data->avdd) {
            regulator_disable(core_data->avdd);
        }
        core_data->power_on = 0;

        //config INT pin as input pull-down after touch ic power off
        goodix_ts_pinctrl_select_suspend(core_data);
}

static int goodix_thp_gpio_setup(struct goodix_thp_core *core_data)
{
        struct goodix_thp_board_data *ts_bdata = board_data(core_data);
        struct thp_ts_device *ts_dev = core_data->ts_dev;
        int r = 0;

        ts_info(ts_dev->dev, "GPIO setup,reset-gpio:%d, irq-gpio:%d",
                ts_bdata->reset_gpio, ts_bdata->irq_gpio);

        /*
         * after kenerl3.13, gpio_ api is deprecated, new
         * driver should use gpiod_ api.
         */
        r = devm_gpio_request_one(&core_data->pdev->dev, ts_bdata->reset_gpio,
                                  GPIOF_OUT_INIT_LOW, "ts_reset_gpio");
        if (r < 0) {
                ts_err(ts_dev->dev, "Failed to request reset gpio, r:%d", r);
                return r;
        }

        r = devm_gpio_request_one(&core_data->pdev->dev, ts_bdata->irq_gpio,
                                  GPIOF_IN, "ts_irq_gpio");
        if (r < 0) {
                ts_err(ts_dev->dev, "Failed to request irq gpio, r:%d", r);
                return r;
        }

        if (ts_bdata->iovdd_gpio > 0) {
            r = devm_gpio_request_one(&core_data->pdev->dev, ts_bdata->iovdd_gpio,
                GPIOF_OUT_INIT_LOW, "ts_iovdd_gpio");
            if (r < 0) {
                ts_err(ts_dev->dev, "Failed to request iovdd-gpio, r:%d", r);
                return r;
            }
        }

        if (ts_bdata->avdd_gpio > 0) {
            r = devm_gpio_request_one(&core_data->pdev->dev, ts_bdata->avdd_gpio,
                GPIOF_OUT_INIT_LOW, "ts_avdd_gpio");
            if (r < 0) {
                ts_err(ts_dev->dev, "Failed to request avdd-gpio, r:%d", r);
                return r;
            }
        }

        return 0;
}""",
    """        (void)iovdd_gpio;
        (void)avdd_gpio;
        if (core_data->iovdd) {
                r = regulator_enable(core_data->iovdd);
                if (unlikely(r)) {
                        ts_err(ts_dev->dev, "Failed to enable iovdd:%d", r);
                        goto power_off;
                }
                usleep_range(3000, 3100);
        }

        if (core_data->avdd) {
                r = regulator_enable(core_data->avdd);
                if (unlikely(r)) {
                        ts_err(ts_dev->dev, "Failed to enable avdd:%d", r);
                        goto power_off;
                }
                usleep_range(15000, 15100);
        }

        gpiod_set_value_cansleep(ts_bdata->reset_gpiod, 1);
        msleep(50);
        core_data->power_on = 1;
        return 0;

power_off:
        goodix_ts_pinctrl_select_suspend(core_data);
        gpiod_set_value_cansleep(ts_bdata->reset_gpiod, 0);
        if (core_data->iovdd)
                regulator_disable(core_data->iovdd);
        if (core_data->avdd)
                regulator_disable(core_data->avdd);
        return r;
}

static void goodix_thp_power_off(struct goodix_thp_core *core_data)
{
        struct goodix_thp_board_data *ts_bdata = board_data(core_data);
        struct thp_ts_device *ts_dev = core_data->ts_dev;

        ts_info(ts_dev->dev, "Device power off");
        if (unlikely(core_data->power_on == 0))
                return;

        gpiod_set_value_cansleep(ts_bdata->reset_gpiod, 0);
        if (core_data->iovdd)
                regulator_disable(core_data->iovdd);
        if (core_data->avdd)
                regulator_disable(core_data->avdd);
        core_data->power_on = 0;
        goodix_ts_pinctrl_select_suspend(core_data);
}

static int goodix_thp_gpio_setup(struct goodix_thp_core *core_data)
{
        struct goodix_thp_board_data *ts_bdata = board_data(core_data);
        struct device *dev = core_data->ts_dev->dev;

        ts_bdata->reset_gpiod = devm_gpiod_get(dev, "reset", GPIOD_OUT_LOW);
        if (IS_ERR(ts_bdata->reset_gpiod))
                return dev_err_probe(dev, PTR_ERR(ts_bdata->reset_gpiod),
                                     "Failed to get reset-gpios\\n");
        return 0;
}""",
    "goodix_thp.c modern gpiod power_on/power_off/gpio_setup",
)
replace_once(
    THP_C,
    """static int goodix_thp_gesture_irq_handler(struct goodix_thp_core *core_data)
{
        int r = 0;
        u8 clean_data = 0;
        u8 temp_data[GESTURE_KEY_DATA_LEN] = {0};
        u32 ges_addr = core_data->ts_dev->board_data.ges_addr;
        u16 gsx_data = ~core_data->gesture_enable;
        struct thp_ts_device *ts_dev = core_data->ts_dev;
        struct gesture_event_data mmi_event;
        static  unsigned  long  start = 0;
        int fod_down_interval = 0;
        int fod_down = core_data->zerotap_data[0];

        if (ges_addr == 0) {
                ts_err(ts_dev->dev, "gesture addr has not been assigned");
                goto exit;
        }

        /* get gesture data */
        r = ts_dev->hw_ops->read(ts_dev, ges_addr, temp_data, sizeof(temp_data));
        if (r < 0 || ((temp_data[0] & GESTURE_DATA_TYPE) == 0)) {
                ts_err(ts_dev->dev, "Read gesture data failed, r=%d, data[0]=0x%x",
                                r, temp_data[0]);
                goto re_send_ges_cmd;
        }

        /* check gesture data */
        if (checksum16_cmp(temp_data, GESTURE_DATA_HEAD_LEN, GOODIX_LE_MODE)) {
                ts_err(ts_dev->dev, "gesture data head check failed");
                ts_err(ts_dev->dev, "%*ph", GESTURE_DATA_HEAD_LEN, temp_data);
                goto re_send_ges_cmd;
        }

        /* save gesture data */
        memcpy(core_data->gesture_data, temp_data, sizeof(temp_data));

        switch (temp_data[4]) {
        case 0xCC: //double tap
                ts_info(ts_dev->dev, "get gesture event: Double tap");
                mmi_event.evcode =4;
                mmi_event.evdata.x = le16_to_cpup((__le16 *)&temp_data[8]);
                mmi_event.evdata.y = le16_to_cpup((__le16 *)&temp_data[10]);
#ifdef CONFIG_THP_FOLD
                if (core_data->pdev->id)
                    core_data->imports->report_cli_gesture(&mmi_event);
                else
#endif
                core_data->imports->report_gesture(&mmi_event);
                break;
        case 0x63: // C
                ts_info(ts_dev->dev, "get gesture event: C");
                break;
        case 0x65: // E
                ts_info(ts_dev->dev, "get gesture event: E");
                break;
        case 0x6D: // M
                ts_info(ts_dev->dev, "get gesture event: M");
                break;
        case 0x77: // W
                ts_info(ts_dev->dev, "get gesture event: W");
                break;
        case 0x40: // A
                ts_info(ts_dev->dev, "get gesture event: A");
                break;
        case 0x66: // F
                ts_info(ts_dev->dev, "get gesture event: F");
                break;
        case 0x6F: // O
                ts_info(ts_dev->dev, "get gesture event: O");
                break;
        case 0xAA: // R2L
                ts_info(ts_dev->dev, "get gesture event: right to left");
                break;
        case 0xBB: // L2R
                ts_info(ts_dev->dev, "get gesture event: left to right");
                break;
        case 0xBA: // UP
                ts_info(ts_dev->dev, "get gesture event: up");
                break;
        case 0xAB: // DOWN
                ts_info(ts_dev->dev, "get gesture event: down");
                break;
        case 0x46: // FP_DOWN
                fod_down_interval = (int)jiffies_to_msecs(jiffies-start);
                //goodix firmware do not send coordinate, need mmi touch to define a vaild coordinate thru dts
                mmi_event.evcode = 2;
                mmi_event.evdata.x= 0;
                mmi_event.evdata.y= 0;

                ts_info(ts_dev->dev, "Get FOD-DOWN gesture:%d interval:%d",fod_down,fod_down_interval);
                if(fod_down_interval > 2000)
                        fod_down = 0;
                if(fod_down_interval > 0 && fod_down_interval < 250 && fod_down) {
                        goto exit;
                }
                start = jiffies;
                //maximum allow send down event 7 times
                if(fod_down < 6)
                        core_data->imports->report_gesture(&mmi_event);
                fod_down++;

                break;
        case 0x55: // FP_UP
                ts_info(ts_dev->dev, "Get FOD-UP gesture");
                mmi_event.evcode = 3;
                mmi_event.evdata.x= 0;
                mmi_event.evdata.y= 0;
                core_data->imports->report_gesture(&mmi_event);
                fod_down = 0;
                break;
        case 0x4C: // single tap
                ts_info(ts_dev->dev, "get gesture event: single tap");
                mmi_event.evcode =1;
                mmi_event.evdata.x = le16_to_cpup((__le16 *)&temp_data[8]);
                mmi_event.evdata.y = le16_to_cpup((__le16 *)&temp_data[10]);
#ifdef CONFIG_THP_FOLD
                if (core_data->pdev->id)
                    core_data->imports->report_cli_gesture(&mmi_event);
                else
#endif
                core_data->imports->report_gesture(&mmi_event);
                break;
        default:
                ts_err(ts_dev->dev, "not support gesture type %x", temp_data[4]);
                break;
        }


        goto exit;

re_send_ges_cmd:
        /* resend gesture cmd */
        if(ts_dev->hw_ops->send_cmd(ts_dev, CMD_GESTURE, gsx_data))
                ts_info(ts_dev->dev, "warning: failed re_send gesture cmd");
exit:
        clean_data = 0;
        ts_dev->hw_ops->write(ts_dev, ges_addr, &clean_data, 1);
        core_data->zerotap_data[0] = fod_down;
        return 0;
}""",
    """static int goodix_thp_gesture_irq_handler(struct goodix_thp_core *core_data)
{
        struct thp_ts_device *ts_dev = core_data->ts_dev;
        u32 ges_addr = ts_dev->board_data.ges_addr;
        u16 gsx_data = ~core_data->gesture_enable;
        u8 temp_data[GESTURE_KEY_DATA_LEN] = { 0 };
        u8 clean_data = 0;
        int r;

        if (!ges_addr)
                return 0;
        r = ts_dev->hw_ops->read(ts_dev, ges_addr, temp_data, sizeof(temp_data));
        if (r < 0 || !(temp_data[0] & GESTURE_DATA_TYPE) ||
            checksum16_cmp(temp_data, GESTURE_DATA_HEAD_LEN, GOODIX_LE_MODE)) {
                ts_dev->hw_ops->send_cmd(ts_dev, CMD_GESTURE, gsx_data);
        } else if (temp_data[4] == 0xCC || temp_data[4] == 0x4C) {
                input_report_key(core_data->input_dev, KEY_WAKEUP, 1);
                input_sync(core_data->input_dev);
                input_report_key(core_data->input_dev, KEY_WAKEUP, 0);
                input_sync(core_data->input_dev);
        }
        ts_dev->hw_ops->write(ts_dev, ges_addr, &clean_data, 1);
        return 0;
}""",
    "goodix_thp.c mainline gesture handler without mmi_event",
)
replace_once(
    THP_C,
    """        if (unlikely(!affinity_initialized)) {
            cpumask_clear(&cpumask);
            cpumask.bits[0] = core_data->ts_dev->board_data.cpu_mask;
            if (set_cpus_allowed_ptr(current, &cpumask) != 0) {
                ts_err(ts_dev->dev, "Failed to set CPU affinity");
            } else {
                ts_info(ts_dev->dev, "CPU affinity set to mask 0x%lx", cpumask.bits[0]);
            }
            affinity_initialized = true;
        }""",
    """        if (unlikely(!affinity_initialized)) {
            (void)cpumask;
            affinity_initialized = true;
        }""",
    "goodix_thp.c safe threaded IRQ without RT FIFO pinning",
)
replace_once(
    THP_C,
    """        /* suspend irq handler */
        if (unlikely(core_data->suspended && core_data->gesture_enable)) {
                goodix_thp_gesture_irq_handler(core_data);
                goto exit;
        }""",
    """        if (core_data->fallback_active && atomic_read(&core_data->thp_opened) == 0) {
                goodix_thp_fb_handle_irq(core_data);
                goto exit;
        }

        /* suspend irq handler */
        if (unlikely(core_data->suspended && core_data->gesture_enable)) {
                goodix_thp_gesture_irq_handler(core_data);
                goto exit;
        }""",
    "goodix_thp.c dispatch to kernel fallback solver when /dev/thp closed",
)
replace_once(
    THP_C,
    """        int r;
        struct irq_desc *desc;
        struct task_struct *task;
        struct sched_param param = { .sched_priority = 0 };

        /* if ts_bdata-> irq is invalid */
        if (ts_bdata->irq <= 0)
                core_data->irq = gpio_to_irq(ts_bdata->irq_gpio);
        else
                core_data->irq = ts_bdata->irq;

        ts_info(ts_dev->dev, "IRQ:%u,flags:%d", core_data->irq, (int)ts_bdata->irq_flags);

        if (core_data->pdev->id == 0)
                sprintf(core_data->irq_name, "%s", GOODIX_CORE_DRIVER_NAME);
        else
                sprintf(core_data->irq_name, "%s%d", GOODIX_CORE_DRIVER_NAME, core_data->pdev->id);
        r = devm_request_threaded_irq(&core_data->pdev->dev,
                                      core_data->irq, NULL,
                                      goodix_thp_threadirq_func,
                                      ts_bdata->irq_flags | IRQF_ONESHOT,
                                      core_data->irq_name,
                                      core_data);

        if (r < 0) {
                ts_err(ts_dev->dev, "Failed to requeset threaded irq:%d", r);
                return r;
        }

        //get irq description
        desc = irq_to_desc(core_data->irq);
        if (!desc) {
            return -EINVAL;
        }
        //get task_struct of kernel thread
        task = desc->action->thread;
        //set prio
        param.sched_priority = ts_bdata->sched_priority;
        sched_setscheduler_nocheck(task, SCHED_FIFO, &param);""",
    """        int r;

        core_data->irq = ts_bdata->irq;
        if (core_data->irq <= 0)
                return -EINVAL;

        ts_info(ts_dev->dev, "IRQ:%u,flags:%d", core_data->irq, (int)ts_bdata->irq_flags);

        if (core_data->pdev->id == 0)
                snprintf(core_data->irq_name, sizeof(core_data->irq_name), "%s", GOODIX_CORE_DRIVER_NAME);
        else
                snprintf(core_data->irq_name, sizeof(core_data->irq_name), "%s%d", GOODIX_CORE_DRIVER_NAME, core_data->pdev->id);
        r = devm_request_threaded_irq(&core_data->pdev->dev,
                                      core_data->irq, NULL,
                                      goodix_thp_threadirq_func,
                                      ts_bdata->irq_flags | IRQF_ONESHOT,
                                      core_data->irq_name,
                                      core_data);
        if (r < 0) {
                ts_err(ts_dev->dev, "Failed to request threaded irq:%d", r);
                return r;
        }""",
    "goodix_thp.c drop irq_to_desc and sched_setscheduler_nocheck",
)
replace_once(
    THP_C,
    """        /* alloc input_dev */
        pen_dev = input_allocate_device();""",
    """        if (!ts_dev->board_data.stylus_mode_ctrl)
                return 0;
        /* alloc input_dev */
        pen_dev = input_allocate_device();""",
    "goodix_thp.c make pen_dev optional",
)
replace_once(
    THP_C,
    """void goodix_thp_pen_input_dev_exit(struct goodix_thp_core *core_data)
{
        input_unregister_device(core_data->pen_dev);
        input_free_device(core_data->pen_dev);
}""",
    """static void goodix_thp_pen_input_dev_exit(struct goodix_thp_core *core_data)
{
        if (core_data->pen_dev) {
                input_unregister_device(core_data->pen_dev);
                core_data->pen_dev = NULL;
        }
}""",
    "goodix_thp.c guard pen_dev exit",
)
replace_once(
    THP_C,
    """        //release stylus
        input_report_key(pen_dev, BTN_TOUCH, 0);
        input_report_key(pen_dev, BTN_TOOL_PEN, 0);
        input_sync(pen_dev);""",
    """        if (pen_dev) {
                input_report_key(pen_dev, BTN_TOUCH, 0);
                input_report_key(pen_dev, BTN_TOOL_PEN, 0);
                input_sync(pen_dev);
        }""",
    "goodix_thp.c guard pen_dev in force_release_all",
)
replace_once(
    THP_C,
    """        if (data.touch[STYLUS_TRACK_ID].touch_valid == 1) {
                stylus_data = &data.touch[STYLUS_TRACK_ID];
                int is_hover = (stylus_data->p == 0) ? 1 : 0;
                int is_touch = !is_hover;""",
    """        if (pen_dev && data.touch[STYLUS_TRACK_ID].touch_valid == 1) {
                int is_hover, is_touch;

                stylus_data = &data.touch[STYLUS_TRACK_ID];
                is_hover = (stylus_data->p == 0) ? 1 : 0;
                is_touch = !is_hover;""",
    "goodix_thp.c guard pen_dev + C90 decl in set_coordinate",
)
replace_once(
    THP_C,
    """                // release stylus
                input_report_key(pen_dev, BTN_TOUCH, 0);
                input_report_key(pen_dev, BTN_TOOL_PEN, 0);
                input_sync(pen_dev);""",
    """                if (pen_dev) {
                        input_report_key(pen_dev, BTN_TOUCH, 0);
                        input_report_key(pen_dev, BTN_TOOL_PEN, 0);
                        input_sync(pen_dev);
                }""",
    "goodix_thp.c guard pen_dev release in set_coordinate",
)
replace_once(
    THP_C,
    """                                ts_info(tdev->dev, "touch_health - Finger[%d] DOWN: x=%d, y=%d, major=%d",
                                    i,
                                    CALC_ACTUAL_COORD(data.touch[i].x, scaling_factor),
                                    CALC_ACTUAL_COORD(data.touch[i].y, scaling_factor),
                                    data.touch[i].major);
                            } else {
                                // UP event
                                ts_info(tdev->dev, "touch_health - Finger[%d] UP", i);""",
    """                                ts_debug(tdev->dev, "Finger[%d] DOWN: x=%d, y=%d, major=%d",
                                    i,
                                    CALC_ACTUAL_COORD(data.touch[i].x, scaling_factor),
                                    CALC_ACTUAL_COORD(data.touch[i].y, scaling_factor),
                                    data.touch[i].major);
                            } else {
                                ts_debug(tdev->dev, "Finger[%d] UP", i);""",
    "goodix_thp.c quiet per-finger dmesg spam",
)
replace_once(
    THP_C,
    """static ssize_t goodix_thp_irq_info_show(struct device *dev,
                       struct device_attribute *attr,
                       char *buf)
{
        struct goodix_thp_core *core_data = dev_get_drvdata(dev);
        struct goodix_thp_board_data *ts_bdata = board_data(core_data);
        struct irq_desc *desc;
        size_t offset = 0;
        int r;

        r = snprintf(&buf[offset], PAGE_SIZE, "irq:%u\\n", core_data->irq);
        if (r < 0)
                return -EINVAL;

        offset += r;
        r = snprintf(&buf[offset], PAGE_SIZE - offset, "state:%s\\n",
             (core_data->irq_state) ?
             "enabled" : "disabled");
        if (r < 0)
                return -EINVAL;

        desc = irq_to_desc(core_data->irq);
        if (desc) {
                offset += r;
                r = snprintf(&buf[offset], PAGE_SIZE - offset, "disable-depth:%d\\nirq disable:%s\\n",
                        desc->depth, (desc->status_use_accessors & IRQ_DISABLE_UNLAZY ?"unlazy" : "lazy"));
                if (r < 0)
                return -EINVAL;
        }

        offset += r;
        r = snprintf(&buf[offset], PAGE_SIZE - offset, "trigger-count:%zu\\n",
                core_data->irq_trig_cnt);
        if (r < 0)
                return -EINVAL;

        offset += r;
        r = snprintf(&buf[offset], PAGE_SIZE - offset, "irq gpio level:%s\\n",
                (gpio_get_value(ts_bdata->irq_gpio) ?"HIGH" : "LOW"));
        if (r < 0)
                return -EINVAL;

        offset += r;
        return offset;
}""",
    """static ssize_t goodix_thp_mode_show(struct device *dev,
                       struct device_attribute *attr, char *buf)
{
        struct goodix_thp_core *cd = dev_get_drvdata(dev);

        return sysfs_emit(buf, "%s\\n",
                          atomic_read(&cd->thp_opened) > 0 ? "odm_tsc" : "kernel_fallback");
}

static DEVICE_ATTR(mode, 0444, goodix_thp_mode_show, NULL);

static ssize_t goodix_thp_irq_info_show(struct device *dev,
                       struct device_attribute *attr,
                       char *buf)
{
        struct goodix_thp_core *core_data = dev_get_drvdata(dev);

        return sysfs_emit(buf, "irq:%d\\nstate:%s\\ntrigger-count:%zu\\nmode:%s\\n",
                          core_data->irq,
                          core_data->irq_state ? "enabled" : "disabled",
                          core_data->irq_trig_cnt,
                          atomic_read(&core_data->thp_opened) > 0 ? "odm_tsc" : "kernel_fallback");
}""",
    "goodix_thp.c clean irq_info + add mode sysfs",
)
replace_once(
    THP_C,
    "        &dev_attr_irq_info.attr,\n        NULL,",
    "        &dev_attr_mode.attr,\n        &dev_attr_irq_info.attr,\n        NULL,",
    "goodix_thp.c expose mode in sysfs_attrs",
)
replace_once(THP_C, "#elif IS_ENABLED(CONFIG_FB)\nstatic int goodix_thp_fb_notifier_callback", "#elif 0\nstatic int goodix_thp_fb_notifier_callback", "goodix_thp.c disable legacy FB notifier fn")
replace_once(
    THP_C,
    "        core_data->frame_mmap_list.buf = kmalloc(MMAP_BUFFER_SIZE, GFP_KERNEL);",
    """        core_data->frame_mmap_list.buf = alloc_pages_exact(PAGE_ALIGN(MMAP_BUFFER_SIZE), GFP_KERNEL | __GFP_ZERO);
        if (!core_data->frame_mmap_list.buf)
                return -ENOMEM;
        atomic_set(&core_data->thp_opened, 0);
        core_data->target_report_rate = REPORT_RATE_CMD_360HZ;""",
    "goodix_thp.c page-aligned mmap buf + init dual-mode state",
)
replace_once(
    THP_C,
    "        INIT_DELAYED_WORK(&core_data->post_resume_work, goodix_ts_mmi_post_resume);",
    "        INIT_DELAYED_WORK(&core_data->post_resume_work, goodix_thp_post_resume_360hz);",
    "goodix_thp.c wire 360Hz post_resume_work",
)
replace_once(
    THP_C,
    """        if (core_data->ts_dev->board_data.stylus_interpolation_ctrl) {
                core_data->rate_configs = parse_stylus_report_rate_config(tdev->dev, &core_data->config_count);
                if (!core_data->rate_configs) {
                        ts_err(tdev->dev, "Failed to parse stylus rate config");
                        goto err_irq_setup;
                }
        }""",
    "        /* stylus_interpolation_ctrl not used on avr */",
    "goodix_thp.c drop stylus_report_rate_config parse",
)
replace_once(
    THP_C,
    """#elif IS_ENABLED(CONFIG_FB)
        core_data->pm_notif.notifier_call = goodix_thp_fb_notifier_callback;
        r = fb_register_client(&core_data->pm_notif);
        if (r < 0)
                ts_err(tdev->dev, "[FB]Unable to register fb_notifier, ret:%d", r);
#endif""",
    """#endif
        goodix_thp_fb_init(core_data);
        if (core_data->fb && core_data->fb->ready) {
                core_data->fallback_active = true;
                goodix_thp_set_irq_enable(core_data, IRQ_ENABLE_FLAG);
                ts_info(tdev->dev, "boot touch active (kernel fallback -> awaiting odm_tsc)");
        }
        if (drm_is_panel_follower(&core_data->sdev->dev)) {
                core_data->panel_follower.funcs = &goodix_thp_pf_funcs;
                if (!drm_panel_add_follower(&core_data->sdev->dev, &core_data->panel_follower))
                        core_data->panel_follower_added = true;
        }""",
    "goodix_thp.c init fallback solver + drm_panel_follower in probe",
)
replace_once(
    THP_C,
    """#elif IS_ENABLED(CONFIG_FB)
        fb_unregister_client(&core_data->pm_notif);
#endif
        kfree_safe(core_data->frame_mmap_list.buf);
        if (core_data->ts_dev->board_data.stylus_interpolation_ctrl && core_data->rate_configs) {
                free_stylus_report_rate_config(core_data->rate_configs);
        }""",
    """#endif
        if (core_data->panel_follower_added)
                drm_panel_remove_follower(&core_data->panel_follower);
        if (core_data->frame_mmap_list.buf) {
                free_pages_exact(core_data->frame_mmap_list.buf, PAGE_ALIGN(MMAP_BUFFER_SIZE));
                core_data->frame_mmap_list.buf = NULL;
        }""",
    "goodix_thp.c clean remove for panel_follower + pages_exact",
)
replace_once(
    THP_C,
    """                kfree_safe(core_data->frame_mmap_list.buf);""",
    """                if (core_data->frame_mmap_list.buf) {
                        free_pages_exact(core_data->frame_mmap_list.buf, PAGE_ALIGN(MMAP_BUFFER_SIZE));
                        core_data->frame_mmap_list.buf = NULL;
                }""",
    "goodix_thp.c free pages_exact on probe error",
)
replace_once(
    THP_C,
    "static int goodix_thp_probe(struct platform_device *pdev)",
    """static int goodix_thp_pf_disabling(struct drm_panel_follower *follower)
{
        struct goodix_thp_core *cd = container_of(follower, struct goodix_thp_core, panel_follower);
        u8 val[2] = { NOTIFY_TYPE_SCREEN, 0 };

        if (atomic_read(&cd->thp_opened) > 0)
                put_frame_list(cd, REQUEST_TYPE_NOTIFY, val, sizeof(val));
        else
                goodix_thp_suspend(cd);
        return 0;
}

static int goodix_thp_pf_enabled(struct drm_panel_follower *follower)
{
        struct goodix_thp_core *cd = container_of(follower, struct goodix_thp_core, panel_follower);
        u8 val[2] = { NOTIFY_TYPE_SCREEN, 1 };

        if (atomic_read(&cd->thp_opened) > 0) {
                put_frame_list(cd, REQUEST_TYPE_NOTIFY, val, sizeof(val));
        } else {
                goodix_thp_resume(cd);
                if (cd->fallback_active)
                        goodix_thp_fb_recal(cd);
        }
        return 0;
}

static const struct drm_panel_follower_funcs goodix_thp_pf_funcs = {
        .panel_disabling = goodix_thp_pf_disabling,
        .panel_enabled = goodix_thp_pf_enabled,
};

static int goodix_thp_probe(struct platform_device *pdev)""",
    "goodix_thp.c add static drm_panel_follower callbacks before probe",
)
replace_once(
    THP_C,
    "static int goodix_ts_stylus_clk_init(struct goodix_thp_core *core_data)",
    "static __maybe_unused int goodix_ts_stylus_clk_init(struct goodix_thp_core *core_data)",
    "goodix_thp.c mark stylus_clk_init maybe_unused",
)
# Also remove `static int goodix_thp_input_agent_ioctl_get_events` missing prototype warning
replace_once(
    THP_C,
    "int goodix_thp_input_agent_ioctl_get_events(",
    "static int goodix_thp_input_agent_ioctl_get_events(",
    "goodix_thp.c make get_events static",
)
replace_once(
    THP_C,
    "int goodix_thp_enter_tui(void)",
    "static __maybe_unused int goodix_thp_enter_tui(void)",
    "goodix_thp.c static enter_tui",
)
replace_once(
    THP_C,
    "EXPORT_SYMBOL_GPL(goodix_thp_enter_tui);\n",
    "",
    "goodix_thp.c drop enter_tui export",
)
replace_once(
    THP_C,
    "int goodix_thp_exit_tui(void)",
    "static __maybe_unused int goodix_thp_exit_tui(void)",
    "goodix_thp.c static exit_tui",
)
replace_once(
    THP_C,
    "EXPORT_SYMBOL_GPL(goodix_thp_exit_tui);\n",
    "",
    "goodix_thp.c drop exit_tui export",
)
replace_once(
    THP_C,
    "const struct device_type tp_dev_type ={",
    "static const struct device_type tp_dev_type = {",
    "goodix_thp.c make tp_dev_type static",
)

OLD_TS_KCFG = """config TOUCHSCREEN_HIDEEP"""
NEW_TS_KCFG = """source "drivers/input/touchscreen/goodix_thp/Kconfig"

config TOUCHSCREEN_HIDEEP"""
replace_once(TS_KCONFIG, OLD_TS_KCFG, NEW_TS_KCFG, "touchscreen/Kconfig source goodix_thp/Kconfig")

OLD_TS_MK = """obj-$(CONFIG_TOUCHSCREEN_GOODIX_GT9896)\t\t+= goodix_gt9896.o"""
NEW_TS_MK = """obj-$(CONFIG_TOUCHSCREEN_GOODIX_GT9896)\t\t+= goodix_gt9896.o
obj-$(CONFIG_TOUCHSCREEN_GOODIX_THP)\t\t+= goodix_thp/"""
replace_once(TS_MAKEFILE, OLD_TS_MK, NEW_TS_MK, "touchscreen/Makefile add goodix_thp/")

# --- fix51: Genuine 90W Motorola PMIC GLINK OEM fast-charging unlock (qti_glink_charger_v2 + mmi_glink_charger) ---
OLD_PWR_KCFG = """config BATTERY_QCOM_BATTMGR
	tristate "Qualcomm PMIC GLINK battery manager support"
	depends on QCOM_PMIC_GLINK
	depends on I2C || !I2C
	select AUXILIARY_BUS"""

NEW_PWR_KCFG = """config BATTERY_QCOM_BATTMGR
	tristate "Qualcomm PMIC GLINK battery manager support"
	depends on QCOM_PMIC_GLINK
	depends on I2C || !I2C
	select AUXILIARY_BUS
	select CRYPTO_LIB_SHA1
	select CRYPTO_LIB_SHA256"""
replace_once(POWER_KCONFIG, OLD_PWR_KCFG, NEW_PWR_KCFG, "power/supply/Kconfig select CRYPTO_LIB_SHA1+SHA256 for qcom_battmgr")

replace_once(
    BATTMGR_C,
    """#include <linux/auxiliary_bus.h>
#include <linux/delay.h>""",
    """#include <crypto/sha1.h>
#include <crypto/sha2.h>
#include <linux/auxiliary_bus.h>
#include <linux/delay.h>
#include <linux/random.h>""",
    "qcom_battmgr.c include sha1/sha2/random for Motorola 90W OEM auth",
)

replace_once(
    BATTMGR_C,
    """struct qcom_battmgr_asus_oem_write {
	struct pmic_glink_hdr hdr;
	__le32 property;
	__le32 data[ASUS_OEM_DATA_WORDS];
	__le32 data_size;
};""",
    """struct qcom_battmgr_asus_oem_write {
	struct pmic_glink_hdr hdr;
	__le32 property;
	__le32 data[ASUS_OEM_DATA_WORDS];
	__le32 data_size;
};

/*
 * Motorola PMIC GLINK OEM fast-charge protocol (qti_glink_charger_v2 +
 * mmi_glink_charger on Lenovo Legion Y70 2026 / avr, rated 90W max).
 * Probes v2 (0x0102/0x0101) first and falls back to v1 (0x10001/0x10000).
 */
#define MOTO_OEM_OWNER			0x800e
#define MOTO_OEM_READ_V2		0x0101
#define MOTO_OEM_WRITE_V2		0x0102
#define MOTO_OEM_READ_V1		0x10000
#define MOTO_OEM_WRITE_V1		0x10001
#define MOTO_OEM_DATA_BYTES		(ASUS_OEM_DATA_WORDS * sizeof(u32))

#define MOTO_OEM_PROP_CHG_INFO		1
#define MOTO_OEM_PROP_CHG_BC_PMAX	8
#define MOTO_OEM_PROP_CHG_QC_PMAX	9
#define MOTO_OEM_PROP_CHG_PD_PMAX	10
#define MOTO_OEM_PROP_CHG_WLS_PMAX	11
#define MOTO_OEM_PROP_DEMO_MODE		14
#define MOTO_OEM_PROP_FACTORY_MODE	15
#define MOTO_OEM_PROP_FACTORY_VERSION	16
/* In qti_glink_charger_v2.h, IDs >= 27 are shifted +1 vs v1 */
#define MOTO_OEM_PROP_SKU_TYPE_V2	42
#define MOTO_OEM_PROP_HW_REV_V2		43
#define MOTO_OEM_PROP_THERM_PRI_V2	54
#define MOTO_OEM_PROP_THERM_SEC_V2	55
#define MOTO_OEM_PROP_ENCRYPT_V2	60

struct qcom_battmgr_moto_oem_write_req {
	struct pmic_glink_hdr hdr;
	__le32 property;
	u8 data[MOTO_OEM_DATA_BYTES];
	__le32 data_size;
};

struct qcom_battmgr_moto_oem_write_resp {
	struct pmic_glink_hdr hdr;
	__le32 ret_code;
};

struct qcom_battmgr_moto_oem_read_req {
	struct pmic_glink_hdr hdr;
	__le32 property;
	__le32 data_size;
};

struct qcom_battmgr_moto_oem_read_resp {
	struct pmic_glink_hdr hdr;
	__le32 property;
	u8 data[MOTO_OEM_DATA_BYTES];
	__le32 data_size;
};

struct qcom_battmgr_moto_chg_info {
	s32 chrg_uv;
	s32 chrg_ua;
	s32 chrg_type;
	s32 chrg_pmax_mw;
	s32 chrg_present;
	bool chrg_otg_enabled;
	s32 usb_online;
	s32 wls_online;
	s32 wls_tx_enabled;
	s32 icm_sm_st;
	s32 chrg_stat;
};""",
    "qcom_battmgr.c add Motorola 90W OEM PMIC GLINK definitions",
)

replace_once(
    BATTMGR_C,
    """	/*
	 * @lock is used to prevent concurrent power supply requests to the
	 * firmware, as it then stops responding.
	 */
	struct mutex lock;
};""",
    """	struct pmic_glink_client *moto_oem_client;
	struct mutex moto_oem_lock;
	struct completion moto_oem_ack;
	struct completion moto_oem_read_ack;
	u32 moto_oem_ret;
	u32 moto_oem_rx_len;
	u8 moto_oem_rx_buf[MOTO_OEM_DATA_BYTES];
	u32 moto_oem_write_op;
	u32 moto_oem_read_op;
	bool moto_oem_v1;
	bool moto_oem_ready;
	bool moto_oem_configured;
	bool moto_prev_present;
	unsigned long moto_last_auth;
	struct delayed_work moto_chg_work;

	/*
	 * @lock is used to prevent concurrent power supply requests to the
	 * firmware, as it then stops responding.
	 */
	struct mutex lock;
};""",
    "qcom_battmgr.c add Motorola OEM state fields to struct qcom_battmgr",
)

replace_once(
    BATTMGR_C,
    """	case NOTIF_USB_PROPERTY:
		if (battmgr->variant == OPLUS_BATTMGR_SM8750)
			schedule_work(&battmgr->oplus_cid_work);
		power_supply_changed(battmgr->usb_psy);
		break;""",
    """	case NOTIF_USB_PROPERTY:
		if (battmgr->variant == OPLUS_BATTMGR_SM8750)
			schedule_work(&battmgr->oplus_cid_work);
		if (battmgr->moto_oem_client && READ_ONCE(battmgr->moto_oem_ready))
			mod_delayed_work(system_dfl_wq, &battmgr->moto_chg_work,
					 msecs_to_jiffies(500));
		power_supply_changed(battmgr->usb_psy);
		break;""",
    "qcom_battmgr.c trigger Motorola OEM auth refresh on USB plug events",
)

replace_once(
    BATTMGR_C,
    """static void qcom_battmgr_enable_worker(struct work_struct *work)""",
    """static void qcom_battmgr_moto_oem_cb(const void *data, size_t len, void *priv)
{
	struct qcom_battmgr *battmgr = priv;
	const struct pmic_glink_hdr *hdr = data;
	u32 opcode;

	if (len < sizeof(*hdr))
		return;

	opcode = le32_to_cpu(hdr->opcode);
	if (opcode == MOTO_OEM_WRITE_V2 || opcode == MOTO_OEM_WRITE_V1) {
		if (len >= sizeof(struct qcom_battmgr_moto_oem_write_resp)) {
			const struct qcom_battmgr_moto_oem_write_resp *resp = data;

			battmgr->moto_oem_ret = le32_to_cpu(resp->ret_code);
		} else {
			battmgr->moto_oem_ret = 0;
		}
		complete(&battmgr->moto_oem_ack);
	} else if (opcode == MOTO_OEM_READ_V2 || opcode == MOTO_OEM_READ_V1) {
		if (len >= sizeof(struct qcom_battmgr_moto_oem_read_resp)) {
			const struct qcom_battmgr_moto_oem_read_resp *rresp = data;
			u32 sz = min_t(u32, le32_to_cpu(rresp->data_size),
				       sizeof(battmgr->moto_oem_rx_buf));

			memcpy(battmgr->moto_oem_rx_buf, rresp->data, sz);
			battmgr->moto_oem_rx_len = sz;
		} else {
			battmgr->moto_oem_rx_len = 0;
		}
		complete(&battmgr->moto_oem_read_ack);
	}
}

static void qcom_battmgr_moto_oem_pdr(void *priv, int state)
{
	struct qcom_battmgr *battmgr = priv;

	if (state == SERVREG_SERVICE_STATE_UP) {
		WRITE_ONCE(battmgr->moto_oem_ready, true);
		WRITE_ONCE(battmgr->moto_oem_configured, false);
		mod_delayed_work(system_dfl_wq, &battmgr->moto_chg_work, 2 * HZ);
	} else {
		WRITE_ONCE(battmgr->moto_oem_ready, false);
		WRITE_ONCE(battmgr->moto_oem_configured, false);
	}
}

static int qcom_battmgr_moto_oem_write_op(struct qcom_battmgr *battmgr,
					  u32 opcode, u32 prop,
					  const void *val, size_t val_len)
{
	struct qcom_battmgr_moto_oem_write_req req = {
		.hdr.owner = cpu_to_le32(MOTO_OEM_OWNER),
		.hdr.type = cpu_to_le32(PMIC_GLINK_REQ_RESP),
		.hdr.opcode = cpu_to_le32(opcode),
		.property = cpu_to_le32(prop),
		.data_size = cpu_to_le32(val_len),
	};
	unsigned long left;
	int ret;

	static_assert(sizeof(req) == 84);

	if (val_len > sizeof(req.data))
		return -EINVAL;
	memcpy(req.data, val, val_len);

	guard(mutex)(&battmgr->moto_oem_lock);
	if (READ_ONCE(battmgr->detached) || !READ_ONCE(battmgr->moto_oem_ready) ||
	    !battmgr->moto_oem_client)
		return -ENODEV;

	reinit_completion(&battmgr->moto_oem_ack);
	battmgr->moto_oem_ret = 0;

	ret = pmic_glink_send(battmgr->moto_oem_client, &req, sizeof(req));
	if (ret)
		return ret;

	left = wait_for_completion_timeout(&battmgr->moto_oem_ack, 2 * HZ);
	if (!left)
		return -ETIMEDOUT;

	return battmgr->moto_oem_ret ? -EREMOTEIO : 0;
}

static int qcom_battmgr_moto_oem_read(struct qcom_battmgr *battmgr,
				      u32 prop, void *out, size_t out_len)
{
	struct qcom_battmgr_moto_oem_read_req req = {
		.hdr.owner = cpu_to_le32(MOTO_OEM_OWNER),
		.hdr.type = cpu_to_le32(PMIC_GLINK_REQ_RESP),
		.hdr.opcode = cpu_to_le32(battmgr->moto_oem_read_op),
		.property = cpu_to_le32(prop),
		.data_size = cpu_to_le32(out_len),
	};
	unsigned long left;
	int ret;

	if (out_len > sizeof(battmgr->moto_oem_rx_buf))
		return -EINVAL;

	guard(mutex)(&battmgr->moto_oem_lock);
	if (READ_ONCE(battmgr->detached) || !READ_ONCE(battmgr->moto_oem_ready) ||
	    !battmgr->moto_oem_client || !battmgr->moto_oem_read_op)
		return -ENODEV;

	reinit_completion(&battmgr->moto_oem_read_ack);
	battmgr->moto_oem_rx_len = 0;

	ret = pmic_glink_send(battmgr->moto_oem_client, &req, sizeof(req));
	if (ret)
		return ret;

	left = wait_for_completion_timeout(&battmgr->moto_oem_read_ack, 2 * HZ);
	if (!left)
		return -ETIMEDOUT;
	if (battmgr->moto_oem_rx_len < out_len)
		return -ENODATA;

	memcpy(out, battmgr->moto_oem_rx_buf, out_len);
	return 0;
}

static int qcom_battmgr_moto_send_auth(struct qcom_battmgr *battmgr)
{
	static const char sha1_key[] = "MOTO-EXTREME-WLC";
	static const char hmac_key[] = "Motorola-Hyper-Proprietary-2021Gen1";
	u8 rand_bytes[4], sha1_in[SHA1_DIGEST_SIZE], hmac_in[16];
	u8 sha1_dig[SHA1_DIGEST_SIZE], hmac_dig[SHA256_DIGEST_SIZE];
	__le32 payload[12];
	u32 prop_id = MOTO_OEM_PROP_ENCRYPT_V2 + (battmgr->moto_oem_v1 ? -1 : 0);
	int i;

	get_random_bytes(rand_bytes, sizeof(rand_bytes));
	for (i = 0; i < 4; i++) {
		u8 ch = (rand_bytes[i] % 26) + 'a';

		sha1_in[i] = ch;
		hmac_in[i * 4 + 0] = 0;
		hmac_in[i * 4 + 1] = 0;
		hmac_in[i * 4 + 2] = 0;
		hmac_in[i * 4 + 3] = ch;
		payload[i] = cpu_to_le32(ch);
	}
	memcpy(sha1_in + 4, sha1_key, sizeof(sha1_key) - 1);
	sha1(sha1_in, sizeof(sha1_in), sha1_dig);
	/* Motorola trusted_hmac passes sizeof(hmac_key) including trailing NUL (36B) */
	hmac_sha256_usingrawkey(hmac_key, sizeof(hmac_key),
				hmac_in, sizeof(hmac_in), hmac_dig);

	for (i = 0; i < 4; i++) {
		u32 hv = ((u32)hmac_dig[4 * i + 0] << 24) |
			 ((u32)hmac_dig[4 * i + 1] << 16) |
			 ((u32)hmac_dig[4 * i + 2] << 8) |
			 (u32)hmac_dig[4 * i + 3];
		u32 sv = ((u32)sha1_dig[4 * i + 0] << 24) |
			 ((u32)sha1_dig[4 * i + 1] << 16) |
			 ((u32)sha1_dig[4 * i + 2] << 8) |
			 (u32)sha1_dig[4 * i + 3];

		payload[4 + i] = cpu_to_le32(hv);
		payload[8 + i] = cpu_to_le32(sv);
	}

	return qcom_battmgr_moto_oem_write_op(battmgr, battmgr->moto_oem_write_op,
					      prop_id, payload, sizeof(payload));
}

static void qcom_battmgr_moto_chg_worker(struct work_struct *work)
{
	struct qcom_battmgr *battmgr = container_of(to_delayed_work(work),
						    struct qcom_battmgr, moto_chg_work);
	struct qcom_battmgr_moto_chg_info info;
	__le32 v0 = cpu_to_le32(0);
	__le32 bc_pmax = cpu_to_le32(10000);
	__le32 qc_pmax = cpu_to_le32(20000);
	__le32 pd_pmax = cpu_to_le32(90000);
	__le32 wls_pmax = cpu_to_le32(30000);
	__le32 th_pri = cpu_to_le32(4000000);
	__le32 th_sec = cpu_to_le32(8400000);
	__le16 hw_rev = cpu_to_le16(0x8300);
	u8 sku_type = 1; /* MMI_CHARGER_SKU_PRC */
	int shift, r_v2, r_v1, r_sku, r_hw, r_pd, r_th1, r_th2, r_auth;

	if (READ_ONCE(battmgr->detached) || !READ_ONCE(battmgr->moto_oem_ready))
		return;

	if (!battmgr->moto_oem_write_op) {
		r_v2 = qcom_battmgr_moto_oem_write_op(battmgr, MOTO_OEM_WRITE_V2,
						      MOTO_OEM_PROP_FACTORY_MODE,
						      &v0, sizeof(v0));
		if (!r_v2) {
			battmgr->moto_oem_write_op = MOTO_OEM_WRITE_V2;
			battmgr->moto_oem_read_op = MOTO_OEM_READ_V2;
			battmgr->moto_oem_v1 = false;
		} else {
			r_v1 = qcom_battmgr_moto_oem_write_op(battmgr, MOTO_OEM_WRITE_V1,
							      MOTO_OEM_PROP_FACTORY_MODE,
							      &v0, sizeof(v0));
			if (!r_v1) {
				battmgr->moto_oem_write_op = MOTO_OEM_WRITE_V1;
				battmgr->moto_oem_read_op = MOTO_OEM_READ_V1;
				battmgr->moto_oem_v1 = true;
			} else {
				dev_warn(battmgr->dev,
					 "moto 90W OEM probe failed (v2=%d, v1=%d)\\n",
					 r_v2, r_v1);
				return;
			}
		}
	}

	shift = battmgr->moto_oem_v1 ? -1 : 0;

	if (!READ_ONCE(battmgr->moto_oem_configured)) {
		qcom_battmgr_moto_oem_write_op(battmgr, battmgr->moto_oem_write_op,
					       MOTO_OEM_PROP_FACTORY_VERSION, &v0, sizeof(v0));
		r_sku = qcom_battmgr_moto_oem_write_op(battmgr, battmgr->moto_oem_write_op,
						       MOTO_OEM_PROP_SKU_TYPE_V2 + shift,
						       &sku_type, sizeof(sku_type));
		r_hw = qcom_battmgr_moto_oem_write_op(battmgr, battmgr->moto_oem_write_op,
						      MOTO_OEM_PROP_HW_REV_V2 + shift,
						      &hw_rev, sizeof(hw_rev));
		qcom_battmgr_moto_oem_write_op(battmgr, battmgr->moto_oem_write_op,
					       MOTO_OEM_PROP_DEMO_MODE, &v0, sizeof(v0));
		qcom_battmgr_moto_oem_write_op(battmgr, battmgr->moto_oem_write_op,
					       MOTO_OEM_PROP_CHG_BC_PMAX,
					       &bc_pmax, sizeof(bc_pmax));
		qcom_battmgr_moto_oem_write_op(battmgr, battmgr->moto_oem_write_op,
					       MOTO_OEM_PROP_CHG_QC_PMAX,
					       &qc_pmax, sizeof(qc_pmax));
		r_pd = qcom_battmgr_moto_oem_write_op(battmgr, battmgr->moto_oem_write_op,
						      MOTO_OEM_PROP_CHG_PD_PMAX,
						      &pd_pmax, sizeof(pd_pmax));
		qcom_battmgr_moto_oem_write_op(battmgr, battmgr->moto_oem_write_op,
					       MOTO_OEM_PROP_CHG_WLS_PMAX,
					       &wls_pmax, sizeof(wls_pmax));
		r_th1 = qcom_battmgr_moto_oem_write_op(battmgr, battmgr->moto_oem_write_op,
						       MOTO_OEM_PROP_THERM_PRI_V2 + shift,
						       &th_pri, sizeof(th_pri));
		r_th2 = qcom_battmgr_moto_oem_write_op(battmgr, battmgr->moto_oem_write_op,
						       MOTO_OEM_PROP_THERM_SEC_V2 + shift,
						       &th_sec, sizeof(th_sec));
		r_auth = qcom_battmgr_moto_send_auth(battmgr);

		battmgr->moto_last_auth = jiffies;
		WRITE_ONCE(battmgr->moto_oem_configured, true);
		if (!qcom_battmgr_moto_oem_read(battmgr, MOTO_OEM_PROP_CHG_INFO,
						&info, sizeof(info)))
			battmgr->moto_prev_present = !!info.chrg_present;
		dev_info(battmgr->dev,
			 "moto 90W unlock (op=%#x %s): sku=%d hw=%d pd90W=%d th1=%d th2=%d auth=%d present=%d\\n",
			 battmgr->moto_oem_write_op, battmgr->moto_oem_v1 ? "v1" : "v2",
			 r_sku, r_hw, r_pd, r_th1, r_th2, r_auth, battmgr->moto_prev_present);
	} else if (time_after(jiffies, battmgr->moto_last_auth + HZ)) {
		battmgr->moto_last_auth = jiffies;
		if (!qcom_battmgr_moto_oem_read(battmgr, MOTO_OEM_PROP_CHG_INFO,
						&info, sizeof(info))) {
			bool cur_present = !!info.chrg_present;

			if (battmgr->moto_prev_present && !cur_present) {
				r_auth = qcom_battmgr_moto_send_auth(battmgr);
				dev_info(battmgr->dev,
					 "moto 90W unplug re-auth=%d\\n", r_auth);
			} else if (battmgr->moto_prev_present != cur_present) {
				dev_info(battmgr->dev,
					 "moto 90W plug: type=%d pmax=%dmW %dmV %dmA\\n",
					 info.chrg_type, info.chrg_pmax_mw,
					 info.chrg_uv / 1000, info.chrg_ua / 1000);
			}
			battmgr->moto_prev_present = cur_present;
		}
	}
}

static void qcom_battmgr_enable_worker(struct work_struct *work)""",
    "qcom_battmgr.c add Motorola 90W OEM PMIC GLINK client and auth worker",
)

replace_once(
    BATTMGR_C,
    """static void qcom_battmgr_detach(void *data)
{
	struct qcom_battmgr *battmgr = data;

	guard(mutex)(&battmgr->send_lock);
	battmgr->detached = true;
}""",
    """static void qcom_battmgr_detach(void *data)
{
	struct qcom_battmgr *battmgr = data;

	guard(mutex)(&battmgr->send_lock);
	guard(mutex)(&battmgr->moto_oem_lock);
	WRITE_ONCE(battmgr->detached, true);
}""",
    "qcom_battmgr.c guard moto_oem_lock on detach",
)

replace_once(
    BATTMGR_C,
    """	mutex_init(&battmgr->lock);
	ret = devm_mutex_init(dev, &battmgr->send_lock);
	if (ret)
		return ret;
	spin_lock_init(&battmgr->rx_lock);
	init_completion(&battmgr->ack);
	init_completion(&battmgr->service_ready);""",
    """	mutex_init(&battmgr->lock);
	ret = devm_mutex_init(dev, &battmgr->send_lock);
	if (ret)
		return ret;
	ret = devm_mutex_init(dev, &battmgr->moto_oem_lock);
	if (ret)
		return ret;
	spin_lock_init(&battmgr->rx_lock);
	init_completion(&battmgr->ack);
	init_completion(&battmgr->service_ready);
	init_completion(&battmgr->moto_oem_ack);
	init_completion(&battmgr->moto_oem_read_ack);""",
    "qcom_battmgr.c initialize Motorola OEM mutex and completions",
)

replace_once(
    BATTMGR_C,
    """	battmgr->client = devm_pmic_glink_client_alloc(dev, PMIC_GLINK_OWNER_BATTMGR,
						       qcom_battmgr_callback,
						       qcom_battmgr_pdr_notify,
						       battmgr);
	if (IS_ERR(battmgr->client))
		return PTR_ERR(battmgr->client);

	/*
	 * The power supplies are registered before the client and go away
	 * after it: a read in between must not reach the released client.
	 */
	ret = devm_add_action_or_reset(dev, qcom_battmgr_detach, battmgr);
	if (ret)
		return ret;""",
    """	battmgr->client = devm_pmic_glink_client_alloc(dev, PMIC_GLINK_OWNER_BATTMGR,
						       qcom_battmgr_callback,
						       qcom_battmgr_pdr_notify,
						       battmgr);
	if (IS_ERR(battmgr->client))
		return PTR_ERR(battmgr->client);

	if (of_machine_is_compatible("qcom,alor")) {
		battmgr->moto_oem_client = devm_pmic_glink_client_alloc(
			dev, MOTO_OEM_OWNER,
			qcom_battmgr_moto_oem_cb,
			qcom_battmgr_moto_oem_pdr,
			battmgr);
		if (IS_ERR(battmgr->moto_oem_client))
			return PTR_ERR(battmgr->moto_oem_client);
	}

	/*
	 * The power supplies are registered before the client and go away
	 * after it: a read in between must not reach the released client.
	 */
	ret = devm_add_action_or_reset(dev, qcom_battmgr_detach, battmgr);
	if (ret)
		return ret;

	ret = devm_delayed_work_autocancel(dev, &battmgr->moto_chg_work,
					   qcom_battmgr_moto_chg_worker);
	if (ret)
		return ret;""",
    "qcom_battmgr.c alloc Motorola OEM glink client and delayed_work on alor",
)

replace_once(
    BATTMGR_C,
    """	pmic_glink_client_register(battmgr->client);

	battmgr->service_deadline = jiffies + QCOM_BATTMGR_SERVICE_WAIT;""",
    """	pmic_glink_client_register(battmgr->client);
	if (battmgr->moto_oem_client)
		pmic_glink_client_register(battmgr->moto_oem_client);

	battmgr->service_deadline = jiffies + QCOM_BATTMGR_SERVICE_WAIT;""",
    "qcom_battmgr.c register Motorola OEM glink client",
)

# --- fix53: keep host charge_ctrl_end=100 on Motorola SM8550/alor (ADSP reports dormant 80%) ---
replace_once(
    BATTMGR_C,
    """	if (battmgr->variant == ASUS_BATTMGR_AI2202) {
		switch (psp) {
		case POWER_SUPPLY_PROP_CHARGE_CONTROL_START_THRESHOLD:
			val->intval = READ_ONCE(battmgr->info.charge_ctrl_start);
			return 0;
		case POWER_SUPPLY_PROP_CHARGE_CONTROL_END_THRESHOLD:
			val->intval = READ_ONCE(battmgr->info.charge_ctrl_end);
			return 0;
		default:
			break;
		}
	}""",
    """	if (battmgr->variant == ASUS_BATTMGR_AI2202 ||
	    battmgr->variant == QCOM_BATTMGR_SM8550) {
		switch (psp) {
		case POWER_SUPPLY_PROP_CHARGE_CONTROL_START_THRESHOLD:
			val->intval = READ_ONCE(battmgr->info.charge_ctrl_start);
			return 0;
		case POWER_SUPPLY_PROP_CHARGE_CONTROL_END_THRESHOLD:
			val->intval = READ_ONCE(battmgr->info.charge_ctrl_end) ?: CHARGE_CTRL_END_THR_MAX;
			return 0;
		default:
			break;
		}
	}""",
    "qcom_battmgr.c return host charge_ctrl thresholds on SM8550/alor",
)

replace_once(
    BATTMGR_C,
    """		.hdr.opcode = cpu_to_le32(BATTMGR_CHG_CTRL_LIMIT_EN),
		.enable = cpu_to_le32(1),""",
    """		.hdr.opcode = cpu_to_le32(BATTMGR_CHG_CTRL_LIMIT_EN),
		.enable = cpu_to_le32(target_soc < CHARGE_CTRL_END_THR_MAX ? 1 : 0),""",
    "qcom_battmgr.c disable firmware charge limit when target_soc is 100",
)

replace_once(
    BATTMGR_C,
    """	if (battmgr->variant == ASUS_BATTMGR_AI2202) {
		battmgr->info.charge_ctrl_end = CHARGE_CTRL_END_THR_MAX;
		return 0;
	}""",
    """	if (battmgr->variant == ASUS_BATTMGR_AI2202) {
		battmgr->info.charge_ctrl_end = CHARGE_CTRL_END_THR_MAX;
		return 0;
	}
	if (battmgr->variant == QCOM_BATTMGR_SM8550)
		battmgr->info.charge_ctrl_end = CHARGE_CTRL_END_THR_MAX;""",
    "qcom_battmgr.c default charge_ctrl_end to 100 on SM8550/alor",
)

print("[fix_avr] all Stage 1+2+3+4+5+6+7+8 (fix58: aw88461 PID 0x2329 + stock 32-bit/64FS PRIMARY_MI2S_RX) fixes applied successfully")
