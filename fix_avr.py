#!/usr/bin/env python3
"""Apply AVR (Lenovo Legion Y70 2026 / SM8845 alor) mainline bring-up fixes
on top of avr-port.patch inside the cloned linux-perpetua tree.

Stage 1: TLMM reserved ranges, ramoops, portrait 1440x3168 fbcon, relaxed
         fdt-handoff, mainline apps_rsc/rpmhcc, disable incompatible early nodes.
Stage 2: Mainline TCSR (kaanapali), APPS SMMU, GCC USB GDSCs, SPMI + PMIH010x
         eUSB2 repeater, USB HS gadget (SSH 10.77.71.2 + fastbootd), UFS storage,
         and fw_devlink unblocking on gcc-alor / apps_rsc.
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


# 1. Fix alor-avr-base.dts (Stage 1 + Stage 2 SMMU, fixed rails, USB HS gadget, UFS)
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

/* Switch SPMI PMIC arbiter to mainline driver and expose PMIH010x eUSB2 repeater (spmi0 SID 7) */
&pmic_arbiter {
\tcompatible = "qcom,kaanapali-spmi-pmic-arb", "qcom,glymur-spmi-pmic-arb";
};

&spmi0_bus {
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
\t\tbootargs = "rdinit=/init console=tty0 loglevel=7 ignore_loglevel fw_devlink=permissive deferred_probe_timeout=3 clk_ignore_unused pd_ignore_unused cpuidle.off=1 fbcon=nodefer,font:TER16x32 panic=20 bootconfig";

\t\tfdt-handoff {
\t\t\tstock-compatible = "qcom,avr", "motorola,avr",
\t\t\t\t\t   "qcom,alor-qrd", "qcom,alor-mtp",
\t\t\t\t\t   "qcom,alor-atp", "qcom,alor",
\t\t\t\t\t   "qcom,qrd";
\t\t\tkeep-initrd;
\t\t\tkeep-bootargs = "androidboot.slot_suffix=";
\t\t};

\t\t/* Bring-up console: ABL's splash framebuffer, portrait 1440x3168 */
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

replace_once(DTS, OLD_BASE, NEW_BASE, "alor-avr-base.dts Stage 1+2 fixes")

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

# 5. Patch gcc-alor.c: retain USB GDSCs + add on-screen bring-up diagnostic summary
OLD_GCC_INC = """#include <linux/platform_device.h>
#include <linux/regmap.h>"""

NEW_GCC_INC = """#include <linux/delay.h>
#include <linux/of_platform.h>
#include <linux/platform_device.h>
#include <linux/regmap.h>
#include <soc/qcom/cmd-db.h>"""

replace_once(GCC_C, OLD_GCC_INC, NEW_GCC_INC, "gcc-alor.c diag includes")

OLD_GCC_PROBE = """static int gcc_alor_probe(struct platform_device *pdev)
{
\tstruct regmap *regmap;
\tint ret;

\tregmap = qcom_cc_map(pdev, &gcc_alor_desc);
\tif (IS_ERR(regmap))
\t\treturn PTR_ERR(regmap);

\tret = qcom_cc_register_rcg_dfs(regmap, gcc_dfs_clocks,
\t\t\t\t       ARRAY_SIZE(gcc_dfs_clocks));
\tif (ret)
\t\treturn ret;

\tgcc_alor_gdscs[GCC_USB30_PRIM_GDSC] = NULL;
\tgcc_alor_gdscs[GCC_USB3_PHY_GDSC] = NULL;"""

NEW_GCC_PROBE = """static int avr_gcc_calls;
static int avr_gcc_stage;
static int avr_gcc_ret = -999;

static int gcc_alor_probe(struct platform_device *pdev)
{
\tstruct regmap *regmap;
\tint ret;

\tavr_gcc_calls++;
\tavr_gcc_stage = 1;
\tregmap = qcom_cc_map(pdev, &gcc_alor_desc);
\tif (IS_ERR(regmap)) {
\t\tavr_gcc_ret = PTR_ERR(regmap);
\t\treturn avr_gcc_ret;
\t}

\tavr_gcc_stage = 2;
\tret = qcom_cc_register_rcg_dfs(regmap, gcc_dfs_clocks,
\t\t\t\t       ARRAY_SIZE(gcc_dfs_clocks));
\tif (ret) {
\t\tavr_gcc_ret = ret;
\t\treturn ret;
\t}

\tavr_gcc_stage = 3;
\t/* Keep USB GDSCs registered for mainline dwc3-qcom */"""

replace_once(GCC_C, OLD_GCC_PROBE, NEW_GCC_PROBE, "gcc-alor.c retain USB GDSCs + probe tracking")

OLD_GCC_END = """\tret = qcom_cc_really_probe(&pdev->dev, &gcc_alor_desc, regmap);
\tif (ret) {
\t\tdev_err(&pdev->dev, "Failed to register GCC clocks ret=%d\\n", ret);
\t\treturn ret;
\t}

\tdev_info(&pdev->dev, "Registered GCC clocks\\n");

\treturn ret;
}"""

NEW_GCC_END = """\tret = qcom_cc_really_probe(&pdev->dev, &gcc_alor_desc, regmap);
\tavr_gcc_stage = 4;
\tavr_gcc_ret = ret;
\tif (ret) {
\t\tdev_err(&pdev->dev, "Failed to register GCC clocks ret=%d\\n", ret);
\t\treturn ret;
\t}

\tdev_info(&pdev->dev, "Registered GCC clocks\\n");

\treturn ret;
}

static int __init avr_bringup_diag(void)
{
\tstatic const struct {
\t\tconst char *label;
\t\tconst char *path;
\t} nodes[] = {
\t\t{ "apps_rsc",     "/soc/rsc@18900000" },
\t\t{ "rpmhcc",       "/soc/rsc@18900000/clock-controller" },
\t\t{ "gcc",          "/soc/clock-controller@100000" },
\t\t{ "tcsrcc",       "/soc/clock-controller@1fc0000" },
\t\t{ "apps_smmu",    "/soc/apps-smmu@15000000" },
\t\t{ "tlmm",         "/soc/pinctrl@f000000" },
\t\t{ "pmic_arb",     "/soc/arbiter@c400000" },
\t\t{ "eusb2_rptr",   "/soc/arbiter@c400000/spmi@c426000/pmic@7/phy@fd00" },
\t\t{ "usb_hsphy",    "/soc/phy@88e3000" },
\t\t{ "usb_mainline", "/soc/usb@a600000" },
\t\t{ "ufs_mem_phy",  "/soc/phy@1d80000" },
\t\t{ "ufs_mem_hc",   "/soc/ufs@1d84000" },
\t};
\tint i;

\tmsleep(5000);
\tpr_emerg("\\n========== AVR BRING-UP DIAG ==========\\n");
\tpr_emerg("AVR-DIAG: cmd_db_ready=%d gcc_calls=%d stage=%d ret=%d\\n",
\t\t cmd_db_ready(), avr_gcc_calls, avr_gcc_stage, avr_gcc_ret);

\tfor (i = 0; i < ARRAY_SIZE(nodes); i++) {
\t\tstruct device_node *np = of_find_node_by_path(nodes[i].path);
\t\tstruct platform_device *pdev = np ? of_find_device_by_node(np) : NULL;

\t\tpr_emerg("AVR-DIAG: %-12s np=%d pdev=%d drv=%s\\n",
\t\t\t nodes[i].label, !!np, !!pdev,
\t\t\t (pdev && pdev->dev.driver) ? pdev->dev.driver->name : "NONE");
\t\tif (pdev)
\t\t\tput_device(&pdev->dev);
\t\tof_node_put(np);
\t}
\tpr_emerg("========== PAUSING 6s FOR PHOTO ==========\\n");
\tmsleep(6000);
\treturn 0;
}
late_initcall_sync(avr_bringup_diag);"""

replace_once(GCC_C, OLD_GCC_END, NEW_GCC_END, "gcc-alor.c late_initcall_sync diag hook")

# 6. Enable built-in TCSR clock controller in alor.config
OLD_CFG = """CONFIG_CLK_ALOR_GCC=y
CONFIG_PINCTRL_ALOR=y"""

NEW_CFG = """CONFIG_CLK_ALOR_GCC=y
CONFIG_CLK_KAANAPALI_TCSRCC=y
CONFIG_PINCTRL_ALOR=y"""

replace_once(CFG, OLD_CFG, NEW_CFG, "alor.config enable CONFIG_CLK_KAANAPALI_TCSRCC=y")

# 7. Enable readable HiDPI TER16x32 font in devices/avr/kernel.config
OLD_DEV_CFG = """CONFIG_FRAMEBUFFER_CONSOLE=y
CONFIG_FRAMEBUFFER_CONSOLE_DETECT_PRIMARY=y"""

NEW_DEV_CFG = """CONFIG_FRAMEBUFFER_CONSOLE=y
CONFIG_FRAMEBUFFER_CONSOLE_DETECT_PRIMARY=y
CONFIG_FONTS=y
CONFIG_FONT_TER16x32=y"""

replace_once(DEV_CFG, OLD_DEV_CFG, NEW_DEV_CFG, "devices/avr/kernel.config enable TER16x32 font")

print("[fix_avr] all Stage 1+2+diag fixes applied successfully")
