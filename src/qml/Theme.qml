pragma Singleton
import QtQuick

QtObject {
    readonly property color background: "#05080F"
    readonly property color backgroundTop: "#03060C"
    readonly property color backgroundMiddle: "#07101C"
    readonly property color backgroundBottom: "#0A0714"
    readonly property color surface: "#0B1523"
    readonly property color surfaceTop: "#0D1A2A"
    readonly property color surfaceBottom: "#09121F"
    readonly property color inset: "#07111D"
    readonly property color raised: "#10243A"
    readonly property color hover: "#143049"
    readonly property color text: "#E9FCFF"
    readonly property color body: "#D8E9F3"
    readonly property color muted: "#86A6B9"
    readonly property color code: "#8FB3C7"
    readonly property color border: "#25465C"
    readonly property color borderBright: "#2E657D"
    readonly property color divider: "#1D4B60"
    readonly property color grid: "#1C5B73"
    readonly property color brand: "#36F1FF"
    readonly property color brandText: "#69F6FF"
    readonly property color brandOn: "#021116"
    readonly property color primaryStart: "#66F7FF"
    readonly property color primaryHover: "#7DFBFF"
    readonly property color primaryPressed: "#1FB6CC"
    readonly property color primaryEnd: "#22BFD8"
    readonly property color primaryBorder: "#8CF9FF"
    readonly property color ghostSurface: "#0D1C2D"
    readonly property color inputBorder: "#1E6275"
    readonly property color rowAlternate: "#220E1D2B"
    readonly property color accent: "#FF3DBB"
    readonly property color designSurface: "#24132D"
    readonly property color designHover: "#3A1C47"
    readonly property color designTextHover: "#FFC7EA"
    readonly property color success: "#42F5A7"
    readonly property color warning: "#FFC857"
    readonly property color danger: "#FF5C7A"
    readonly property color disabledBackground: "#0A1420"
    readonly property color disabledText: "#4B6474"
    readonly property color cyanGlow: "#2100D9FF"
    readonly property color magentaGlow: "#17FF3DBB"

    readonly property string sansFamily: Qt.platform.os === "windows"
            ? "Microsoft YaHei UI"
            : (Qt.platform.os === "osx" ? "PingFang SC" : "Noto Sans CJK SC")
    readonly property string monoFamily: Qt.platform.os === "windows"
            ? "Cascadia Mono"
            : (Qt.platform.os === "osx" ? "Menlo" : "DejaVu Sans Mono")

    readonly property int fontMicro: 10
    readonly property int fontCodeSmall: 11
    readonly property int fontCaption: 12
    readonly property int fontBody: 13
    readonly property int fontSection: 15
    readonly property int fontBrand: 18
    readonly property int fontTitle: 20

    readonly property int spacingTiny: 4
    readonly property int spacingSmall: 8
    readonly property int spacingMedium: 12
    readonly property int spacingLarge: 16
    readonly property int spacingXLarge: 24
    readonly property int pageMargin: 32
    readonly property int panelCut: 12
    readonly property int buttonCut: 8

    function taskStatusColor(rawStatus) {
        const value = String(rawStatus === undefined || rawStatus === null ? "" : rawStatus).toLowerCase()
        if (value === "failed")
            return danger
        if (value === "success")
            return success
        if (value === "pending" || value === "submitting" || value === "running")
            return brandText
        return muted
    }

    function checkStateColor(state) {
        const value = String(state === undefined || state === null ? "" : state).toLowerCase()
        if (value === "success")
            return success
        if (value === "partial")
            return warning
        if (value === "failed")
            return danger
        if (value === "checking")
            return brandText
        return muted
    }

    function severityColor(severity) {
        const value = String(severity === undefined || severity === null ? "info" : severity).toLowerCase()
        if (value === "error")
            return danger
        if (value === "warning")
            return warning
        return brandText
    }
}
