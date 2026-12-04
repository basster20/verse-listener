import QtQuick
import "../slide"

/*
 * The program canvas: the shared Slide composition at the configured output
 * resolution. NDI grabs this item and the Direct/HDMI windows display it, so
 * both destinations always compose the same bytes from the same theme and
 * program channel.
 */
Rectangle {
    id: root

    objectName: "broadcastCanvas"
    color: "#000000"
    width: App.output.canvasWidth
    height: App.output.canvasHeight

    property var channel: App.presentation.channel("presentation")
    readonly property string mode: root.channel ? root.channel.mode : "live"
    property string text: App.presentation.text
    property string reference: App.presentation.referenceLabel
    property bool showReference: true

    TransitioningSlide {
        anchors.fill: parent
        // Opacity, not visible: removing the subtree from the scene graph made
        // grabToImage() keep returning the black frame after BLACK/CLEAR once
        // RESTORE put it back on air.
        opacity: root.mode === "live" ? 1 : 0
        theme: App.themes.activeTheme
        text: root.text
        reference: root.reference
        showReference: root.showReference
    }

    // CLEAR is the VSL "clear output to empty" action and BLACK is the
    // blackout. Both leave the receiver with black frames while preserving the
    // underlying verse; the modes remain distinct in state, labels and restore.
    Rectangle {
        objectName: "blackoutSurface"
        anchors.fill: parent
        visible: root.mode === "black"
        color: "#000000"
    }

    AlertTicker {
        objectName: "alertTicker"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: Math.max(52, Math.round(App.presentation.activeAlertFontSize * 1.6))
        // VSL alerts can wake a cleared or blacked output; they are drawn
        // above the programme state, never instead of it. The on-air ticker
        // reads the snapshot taken when the alert was sent, not the composer's
        // draft, so an unsent colour change cannot silently alter the output.
        visible: App.presentation.alertActive && App.presentation.activeAlertText !== ""
        text: App.presentation.activeAlertText
        family: App.themes.activeTheme.resolvedFontFamily
        fontSize: App.presentation.activeAlertFontSize
        speed: App.presentation.activeAlertSpeed
        paused: App.presentation.alertPaused
        background: App.presentation.activeAlertBackground
        textColor: App.presentation.activeAlertTextColor
        scroll: App.presentation.activeAlertScroll
        repeatCount: App.presentation.activeAlertScrollCount
        onPassCompleted: App.presentation.completeAlertPass()
    }
}
