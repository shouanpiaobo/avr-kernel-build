#!/usr/bin/env python3
"""Apply AVR (Lenovo Legion Y70 2026 / SM8845 alor) mainline bring-up fixes
on top of avr-port.patch inside the cloned linux-perpetua tree.
"""
from pathlib import Path

ROOT = Path(".")
DTS = ROOT / "arch/arm64/boot/dts/qcom/alor-avr-base.dts"
DTSI = ROOT / "arch/arm64/boot/dts/qcom/alor.dtsi"


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    text = path.read_text(encoding="utf-8")
    count = text.count(old)
    assert count == 1, f"{path}: expected 1 match for {label}, found {count}"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


# 1) &tlmm: mainline gpio-reserved-ranges (vendor qcom,gpios-reserved is ignored
#    by the mainline driver, so it poked TrustZone pins and the XPU hung)
replace_once(
    DTSI,
    '\t\twakeup-parent = <&pdc>;\n\t\tqcom,gpios-reserved =',
    '\t\twakeup-parent = <&pdc>;\n\t\tgpio-reserved-ranges = <36 8>, <46 1>, <56 4>, <72 4>, <148 2>;\n\t\tqcom,gpios-reserved =',
    'tlmm gpio-reserved-ranges',
)

# 2) Motorola stock ramoops region
replace_once(
    DTS,
    '\treserved-memory {\n\t\tcont_splash_mem: cont-splash@fc800000 {',
    '\treserved-memory {\n'
    '\t\tramoops_mem: ramoops@ae000000 {\n'
    '\t\t\tcompatible = "ramoops";\n'
    '\t\t\treg = <0x0 0xae000000 0x0 0x60000>;\n'
    '\t\t\tconsole-size = <0x40000>;\n'
    '\t\t\trecord-size = <0x20000>;\n'
    '\t\t\tno-map;\n'
    '\t\t};\n\n'
    '\t\tcont_splash_mem: cont-splash@fc800000 {',
    'ramoops node',
)

# 3) simple-framebuffer is portrait 1440x3168; drop stdout-path; new bootargs
replace_once(
    DTS,
    '\t\t/* Bring-up console: ABL\'s splash framebuffer, 3168x1440 */\n'
    '\t\tframebuffer: framebuffer@fc800000 {\n'
    '\t\t\tcompatible = "simple-framebuffer";\n'
    '\t\t\treg = <0x0 0xfc800000 0x0 (3168 * 1440 * 4)>;\n'
    '\t\t\twidth = <3168>;\n'
    '\t\t\theight = <1440>;\n'
    '\t\t\tstride = <(3168 * 4)>;\n'
    '\t\t\tformat = "a8r8g8b8";\n'
    '\t\t};',
    '\t\t/* Bring-up console: ABL\'s splash framebuffer, portrait 1440x3168 */\n'
    '\t\tframebuffer: framebuffer@fc800000 {\n'
    '\t\t\tcompatible = "simple-framebuffer";\n'
    '\t\t\treg = <0x0 0xfc800000 0x0 (1440 * 3168 * 4)>;\n'
    '\t\t\twidth = <1440>;\n'
    '\t\t\theight = <3168>;\n'
    '\t\t\tstride = <(1440 * 4)>;\n'
    '\t\t\tformat = "a8r8g8b8";\n'
    '\t\t};',
    'simple-framebuffer portrait',
)
replace_once(
    DTSI,
    '\t\tbootargs = "console=tty0 loglevel=7 panic=60";\n'
    '\t\tstdout-path = "/soc/qcom,qupv3_1_geni_se@ac0000/qcom,qup_uart@a9c000:115200n8";\n',
    '\t\tbootargs = "rdinit=/init console=tty0 loglevel=7 ignore_loglevel clk_ignore_unused pd_ignore_unused cpuidle.off=1 fbcon=nodefer panic=20 bootconfig";\n',
    'bootargs/stdout-path',
)

# 4) fdt-handoff: drop the fragile stock-model, widen stock-compatible
replace_once(
    DTS,
    '\t\tfdt-handoff {\n'
    '\t\t\tstock-compatible = "qcom,alor-qrd", "qcom,alor", "qcom,qrd";\n'
    '\t\t\tstock-model = "avr", "Qualcomm Technologies, Inc. Alor SoC";\n'
    '\t\t\tkeep-initrd;\n'
    '\t\t};',
    '\t\tfdt-handoff {\n'
    '\t\t\tstock-compatible = "qcom,alor-qrd", "qcom,alor", "qcom,qrd",\n'
    '\t\t\t\t\t   "qcom,canoe", "qcom,canoe-qrd", "qcom,canoe-mtp",\n'
    '\t\t\t\t\t   "qcom,alor-mtp", "qcom,alor-cdp";\n'
    '\t\t\tkeep-initrd;\n'
    '\t\t};',
    'fdt-handoff',
)

# 5) apps_rsc / rpmhcc in mainline format, keeping the apps_rsc_drv2 label
old_rsc = '''\tapps_rsc: rsc@18900000 {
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
\t};'''

new_rsc = '''\tapps_rsc: apps_rsc_drv2: rsc@18900000 {
\t\tlabel = "apps_rsc";
\t\tcompatible = "qcom,rpmh-rsc";
\t\treg = <0x0 0x18900000 0x0 0x10000>,
\t\t      <0x0 0x18910000 0x0 0x10000>,
\t\t      <0x0 0x18920000 0x0 0x10000>;
\t\treg-names = "drv-0", "drv-1", "drv-2";
\t\tqcom,drv-count = <3>;
\t\tqcom,drv-id = <2>;
\t\tqcom,tcs-offset = <0xd00>;
\t\tqcom,tcs-distance = <0x2a0>;
\t\tqcom,tcs-config = <ACTIVE_TCS    3>,
\t\t\t\t  <SLEEP_TCS     2>,
\t\t\t\t  <WAKE_TCS      2>,
\t\t\t\t  <CONTROL_TCS   0>,
\t\t\t\t  <FAST_PATH_TCS 1>;
\t\tinterrupts = <GIC_SPI 3 IRQ_TYPE_LEVEL_HIGH>,
\t\t\t     <GIC_SPI 4 IRQ_TYPE_LEVEL_HIGH>,
\t\t\t     <GIC_SPI 5 IRQ_TYPE_LEVEL_HIGH>;
\t\tpower-domains = <&CLUSTER_PD2>;

\t\tapps_bcm_voter: bcm_voter {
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
\t};'''
replace_once(DTSI, old_rsc, new_rsc, 'apps_rsc mainline format')

# 6) disable nodes whose vendor bindings are incompatible
replace_once(
    DTS,
    '\t\t\tkeep-initrd;\n\t\t};\n',
    '\t\t\tkeep-initrd;\n\t\t};\n',
    'handoff anchor',
)
new_tail = '''

/* Perpetua bring-up: nodes whose vendor bindings mainline cannot parse */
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
'''
text = DTS.read_text(encoding="utf-8")
assert '/* Perpetua bring-up: nodes whose vendor bindings' not in text
DTS.write_text(text + new_tail, encoding="utf-8")

print("fix_avr.py: applied 6 bring-up fixes")
