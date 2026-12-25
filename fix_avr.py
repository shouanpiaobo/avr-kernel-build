#!/usr/bin/env python3
"""Apply AVR (Lenovo Legion Y70 2026 / SM8845 alor) mainline bring-up fixes
on top of avr-port.patch inside the cloned linux-perpetua tree.

Stage 1: TLMM reserved ranges, ramoops, portrait 1440x3168 fbcon, relaxed
         fdt-handoff, mainline apps_rsc/rpmhcc, disable incompatible early nodes.
Stage 2: Mainline TCSR (kaanapali), APPS SMMU, 36-bit soc dma-ranges, 19.2 MHz
         bi_tcxo_div2 for GCC, GCC USB GDSCs, SPMI + PMIH010x eUSB2 repeater,
         USB HS gadget (SSH 10.77.71.2 + fastbootd), and UFS storage.
Stage 3: DRM SimpleDRM (/dev/dri/card0 for Denial WM Wayland desktop), PMK8850
         (Power/Vol-Down/RTC/reboot-mode), PMH0101 (Vol-Up + RPMh touch rails),
         AI Assist key, and QUPv3 SE4 SPI + Goodix GT9916 touchscreen.
"""
from pathlib import Path

ROOT = Path(".")
DTS = ROOT / "arch/arm64/boot/dts/qcom/alor-avr-base.dts"
DTSI = ROOT / "arch/arm64/boot/dts/qcom/alor.dtsi"
GCC_C = ROOT / "drivers/clk/qcom/gcc-alor.c"
CFG = ROOT / "arch/arm64/configs/alor.config"
DEV_CFG = ROOT / "devices/avr/kernel.config"


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    text = path.read_text(encoding="utf-8")
    count = text.count(old)
    assert count == 1, f"{path}: expected 1 match for {label}, found {count}"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"[fix_avr] applied: {label}")


# 1a. Add input/regulator headers to alor-avr-base.dts
OLD_INC = """#include "alor-moto-common-base.dtsi" """.rstrip()

NEW_INC = """#include "alor-moto-common-base.dtsi"
#include <dt-bindings/input/linux-event-codes.h>"""

replace_once(DTS, OLD_INC, NEW_INC, "alor-avr-base.dts input/regulator headers")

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

\tts_int_active: ts-int-active-state {
\t\tpins = "gpio55";
\t\tfunction = "gpio";
\t\tdrive-strength = <8>;
\t\tbias-pull-up;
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

/* Expose PMH0101 RPMh regulators (B_E0) for touchscreen power rails (mainline modes: 1=LPM, 2=AUTO) */
&apps_rsc {
\tregulators-pmh0101 {
\t\tcompatible = "qcom,pmh0101-rpmh-regulators";
\t\tqcom,pmic-id = "B_E0";

\t\tvreg_l4b_1p8: ldo4 {
\t\t\tregulator-name = "vreg_l4b_1p8";
\t\t\tregulator-min-microvolt = <1800000>;
\t\t\tregulator-max-microvolt = <1800000>;
\t\t\tregulator-initial-mode = <2>;
\t\t\tregulator-allow-set-load;
\t\t\tregulator-allowed-modes = <1 2>;
\t\t};

\t\tvreg_l14b_3p2: ldo14 {
\t\t\tregulator-name = "vreg_l14b_3p2";
\t\t\tregulator-min-microvolt = <3200000>;
\t\t\tregulator-max-microvolt = <3200000>;
\t\t\tregulator-initial-mode = <2>;
\t\t\tregulator-allow-set-load;
\t\t\tregulator-allowed-modes = <1 2>;
\t\t};
\t};
};

/* Switch SPMI PMIC arbiter to mainline driver and expose PMK8850 (SID 0), PMH0101 (SID 1), PMIH010x (SID 7) */
&pmic_arbiter {
\tcompatible = "qcom,kaanapali-spmi-pmic-arb", "qcom,glymur-spmi-pmic-arb";
};

&spmi0_bus {
\tpmk8850: pmic@0 {
\t\tcompatible = "qcom,pmk8850", "qcom,spmi-pmic";
\t\treg = <0x0 SPMI_USID>;
\t\t#address-cells = <1>;
\t\t#size-cells = <0>;

\t\tpmk8850_pon: pon@1300 {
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

\t\tpmk8850_rtc: rtc@6100 {
\t\t\tcompatible = "qcom,pmk8350-rtc";
\t\t\treg = <0x6100>, <0x6200>;
\t\t\treg-names = "rtc", "alarm";
\t\t\tinterrupts = <0x0 0x62 0x1 IRQ_TYPE_EDGE_RISING>;
\t\t};

\t\tpmk8850_sdam_2: nvram@7100 {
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

\tpmh0101: pmic@1 {
\t\tcompatible = "qcom,pmh0101", "qcom,spmi-pmic";
\t\treg = <0x1 SPMI_USID>;
\t\t#address-cells = <1>;
\t\t#size-cells = <0>;

\t\tpmh0101_gpios: gpio@8800 {
\t\t\tcompatible = "qcom,pmh0101-gpio", "qcom,spmi-gpio";
\t\t\treg = <0x8800>;
\t\t\tgpio-controller;
\t\t\tgpio-ranges = <&pmh0101_gpios 0 0 18>;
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

/* QUPv3 SE4 SPI -> Goodix GT9916 touchscreen (FIFO mode, no ICC/DMA deps) */
&qupv3_se4_i2c {
\tstatus = "disabled";
};

&i3c2 {
\tstatus = "disabled";
};

&qupv3_se4_spi {
\tcompatible = "qcom,geni-spi";
\tclock-names = "se";
\t/delete-property/ interconnects;
\t/delete-property/ interconnect-names;
\t/delete-property/ dmas;
\t/delete-property/ dma-names;
\tstatus = "okay";

\ttouchscreen@0 {
\t\tcompatible = "goodix,gt9916";
\t\treg = <0>;
\t\tspi-max-frequency = <10000000>;
\t\tinterrupts-extended = <&tlmm 55 IRQ_TYPE_EDGE_FALLING>;
\t\treset-gpios = <&tlmm 161 GPIO_ACTIVE_LOW>;
\t\tavdd-supply = <&vreg_l14b_3p2>;
\t\tvddio-supply = <&vreg_l4b_1p8>;
\t\tpinctrl-names = "default";
\t\tpinctrl-0 = <&ts_int_active>;
\t\ttouchscreen-size-x = <1440>;
\t\ttouchscreen-size-y = <3168>;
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

&pdp_scmi {
\tstatus = "disabled";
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
\t\t\tgpios = <&pmh0101_gpios 6 GPIO_ACTIVE_LOW>;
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
\t\tbootargs = "rdinit=/init console=tty0 loglevel=7 ignore_loglevel fw_devlink=permissive clk_ignore_unused pd_ignore_unused cpuidle.off=1 fbcon=nodefer,font:TER16x32 panic=20 bootconfig";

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
\t\tdr_mode = "peripheral";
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
};"""

replace_once(DTS, OLD_BASE, NEW_BASE, "alor-avr-base.dts Stage 1+2+3 fixes")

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

\t\tdcvs_fp: qcom,dcvs-fp {
\t\t\tcompatible = "qcom,dcvs-fp";
\t\t\tqcom,ddr-bcm-name = "MC4";
\t\t\tqcom,llcc-bcm-name = "SH5";
\t\t};
\t};"""

replace_once(DTSI, OLD_RSC, NEW_RSC, "alor.dtsi mainline apps_rsc + rpmhcc")

# 5. Keep USB GDSCs registered in gcc-alor.c (remove downstream CAF nulling)
OLD_GDSC = """\tgcc_alor_gdscs[GCC_USB30_PRIM_GDSC] = NULL;
\tgcc_alor_gdscs[GCC_USB3_PHY_GDSC] = NULL;"""

NEW_GDSC = """\t/* Keep USB GDSCs registered for mainline dwc3-qcom */"""

replace_once(GCC_C, OLD_GDSC, NEW_GDSC, "gcc-alor.c retain USB GDSCs")

# 6. Enable built-in TCSR clock controller in alor.config
OLD_CFG = """CONFIG_CLK_ALOR_GCC=y
CONFIG_PINCTRL_ALOR=y"""

NEW_CFG = """CONFIG_CLK_ALOR_GCC=y
CONFIG_CLK_KAANAPALI_TCSRCC=y
CONFIG_PINCTRL_ALOR=y"""

replace_once(CFG, OLD_CFG, NEW_CFG, "alor.config enable CONFIG_CLK_KAANAPALI_TCSRCC=y")

# 7. Switch to SimpleDRM (/dev/dri/card0), built-in GENI SPI + Goodix Berlin touch + reboot-mode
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
CONFIG_SPI_QCOM_GENI=y
CONFIG_TOUCHSCREEN_GOODIX_BERLIN_SPI=y"""

replace_once(DEV_CFG, OLD_DEV_CFG, NEW_DEV_CFG, "devices/avr/kernel.config Stage 3 SimpleDRM + SPI touch + reboot-mode")

print("[fix_avr] all Stage 1+2+3 fixes applied successfully")
