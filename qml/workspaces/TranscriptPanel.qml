import QtQuick
import QtQuick.Controls
import "../components"

/*
 * Live transcript, backed by the on-device English streaming path.
 * The finalized lines are history; the trailing line is the current partial
 * hypothesis and is drawn differently on purpose. A transcript is not a
 * confirmed passage: only an eligible retrieval row can reach the presentation
 * state, and this panel never presents anything itself.
 */
PanelFrame {
    id: root

    title: "Live transcript"
    showFooter: true
    footerHeight: Design.panelFooterHeight

    readonly property var asr: App.asr
    // The mic-check circle is a VSL functional addition, not a VSL
    // element; below this width the one microphone selector needs the room.
    readonly property bool showMicCheck: width >= 250

    // Empty only while there is genuinely no text; an engine failure keeps
    // its own painted message below, so the empty state stays out of the way.
    empty: root.asr.available && root.asr.transcript === ""
           && root.asr.partialTranscript === ""
    emptyIcon: "mic"
    emptyTitle: root.asr.listening ? "Listening…" : "Ready to listen"
    emptyHint: root.asr.listening ? "Speech appears here as it is recognised."
                                  : "Press Listen to transcribe the sermon."

    // VSL placement: the compact meter sits immediately right of the
    // "Live transcript" title, before the header controls, with the VSL
    // 8 px gap. It reads the one measured level the capture stream publishes;
    // it never opens a second stream and does not animate on its own.
    headerAfterTitle: TranscriptLevelMeter {
        objectName: "transcriptAudioMeter"
        level: root.asr.listening ? root.asr.level : 0
        listening: root.asr.listening
        muted: !root.asr.available || root.asr.phase === "error"
        anchors.verticalCenter: parent.verticalCenter
        Accessible.name: "Microphone input level"
        Accessible.description: root.asr.listening
                                ? "Live input level from the active microphone"
                                : "Microphone stopped"
    }

    headerRight: Row {
        spacing: 8

        // The VSL header carries only the meter and the expand control.
        // The old red/green state bar was an invented addition; the meter's own
        // idle and muted states already report capture state without a second
        // status element.

        Icon {
            name: "maximize"
            size: 16
            color: Design.textPrimary
            anchors.verticalCenter: parent.verticalCenter
        }
    }

    // Kept as a hidden diagnostic source for automation and accessibility; the
    // operator no longer sees a permanent "Listening" caption. It lives in the
    // body, not the header Row: a hidden Text inside that Row still widened the
    // right slot and squeezed the title to "Live tr…" at 1280 logical px.
    Text {
        objectName: "asrStatus"
        visible: false
        width: 0
        height: 0
        text: root.asr.statusText
    }

    // The transcript sits on its own deep surface so the working text has a
    // consistently dark backing in every colour theme.
    Rectangle {
        anchors.fill: parent
        color: Design.transcriptBg
    }

    Item {
        anchors.fill: parent
        anchors.margins: Math.max(8, Design.panelPadding - 2)

        Column {
            width: parent.width
            height: parent.height
            spacing: 8

            Flickable {
                id: scroller
                width: parent.width
                height: parent.height - statusBlock.height - 8
                clip: true
                contentWidth: width
                contentHeight: transcriptColumn.height
                boundsBehavior: Flickable.StopAtBounds

                ScrollBar.vertical: VslScrollBar { }

                Column {
                    id: transcriptColumn
                    width: scroller.width - 12
                    spacing: 6

                    Repeater {
                        model: root.asr.finalLines

                        Text {
                            required property var modelData
                            width: transcriptColumn.width
                            text: modelData.text
                            // Historical lines stay subordinate but readable on
                            // the deep transcript surface.
                            color: Design.transcriptHistory
                            font.family: Design.uiFamily
                            font.pixelSize: Design.fontLabel
                            font.letterSpacing: -0.36 * Design.trackingScale
                            lineHeight: 1.6
                            wrapMode: Text.WordWrap
                        }
                    }

                    Text {
                        objectName: "asrPartial"
                        width: transcriptColumn.width
                        visible: root.asr.partialTranscript !== ""
                        text: root.asr.partialTranscript
                        color: Design.transcriptActive
                        font.family: Design.uiFamily
                        font.pixelSize: Design.fontLabel
                        font.weight: Font.Medium
                        font.letterSpacing: -0.36 * Design.trackingScale
                        lineHeight: 1.6
                        wrapMode: Text.WordWrap
                    }

                    Text {
                        width: transcriptColumn.width
                        visible: root.asr.transcript === ""
                        // Reference A keeps the idle transcript body blank.
                        // Only a real engine failure is painted here.
                        text: root.asr.available ? "" : "Speech engine unavailable. Reinstall LVX or restore its model files."
                        color: Design.transcriptHistory
                        font.family: Design.uiFamily
                        font.pixelSize: Design.fontLabel
                        lineHeight: 1.6
                        wrapMode: Text.WordWrap
                    }
                }

                onContentHeightChanged: contentY = Math.max(0, contentHeight - height)
            }

            Column {
                id: statusBlock
                width: parent.width
                spacing: 3

                Text {
                    objectName: "asrVad"
                    width: parent.width
                    visible: root.asr.listening
                    text: root.asr.speechActive ? "Speech detected"
                                                : "Silence — waiting for speech"
                    color: root.asr.speechActive ? Design.success
                                                 : Design.textDisabled
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontCaption
                }

                Text {
                    objectName: "asrMicHint"
                    width: parent.width
                    visible: root.asr.micCheck.status === "silence"
                             && root.asr.micCheck.hint !== undefined
                    text: root.asr.micCheck.status === "silence"
                          ? root.asr.micCheck.hint : ""
                    color: "#e0a37d"
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontCaption
                    wrapMode: Text.WordWrap
                }

                Text {
                    width: parent.width
                    visible: root.asr.error !== ""
                    text: root.asr.error
                    color: "#e0837d"
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontCaption
                    wrapMode: Text.WordWrap
                }

                Text {
                    objectName: "asrRetrieval"
                    width: parent.width
                    text: root.asr.retrievalActivity
                    visible: text !== ""
                    color: Design.textTertiary
                    elide: Text.ElideRight
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontCaption
                }

            }
        }
    }

    footer: Item {
        anchors.fill: parent

        Row {
            anchors.fill: parent
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            anchors.topMargin: 8
            anchors.bottomMargin: 8
            spacing: 6

            AppButton {
                id: listenButton
                objectName: "asrStartStop"
                compact: true
                height: Math.round(34 * Design.uiScale)
                anchors.verticalCenter: parent.verticalCenter
                label: root.asr.listening ? "Stop" : "Listen"
                icon: root.asr.listening ? "stop" : "circle-play"
                variant: root.asr.listening ? "soft" : "primary"
                enabled: root.asr.listening || root.asr.available
                onClicked: root.asr.listening ? root.asr.stopListening()
                                              : root.asr.startListening()
            }

            Select {
                id: micSelect
                objectName: "asrMicrophone"
                height: Math.round(34 * Design.uiScale)
                fieldHeight: Math.round(34 * Design.uiScale)
                anchors.verticalCenter: parent.verticalCenter
                // Whatever the Listen button and the mic check leave.
                width: Math.max(0, parent.width - listenButton.width - parent.spacing
                                   - (root.showMicCheck ? micCheckBox.width + parent.spacing : 0))
                options: root.asr.microphoneOptions
                value: root.asr.microphoneIndex
                placeholder: root.asr.microphoneIndex < 0 ? "System default"
                                                          : root.asr.microphoneName
                enabled: !root.asr.listening
                onSelected: function (value) {
                    if (!root.asr.selectMicrophone(value))
                        App.notify("Stop listening before changing the microphone")
                }
            }

            Item {
                id: micCheckBox
                width: Math.round(28 * Design.uiScale)
                height: Math.round(28 * Design.uiScale)
                visible: root.showMicCheck
                anchors.verticalCenter: parent.verticalCenter

                Rectangle {
                    anchors.fill: parent
                    radius: 14
                    color: micArea.containsMouse ? Design.buttonHover : Design.buttonBg
                    border.width: 1
                    border.color: Design.buttonBorder
                    scale: micArea.pressed ? Design.pressScale : 1
                    Behavior on color { ColorAnimation { duration: Design.motionFast; easing.type: Easing.OutCubic } }
                    Behavior on scale { NumberAnimation { duration: Design.motionFast; easing.type: Easing.OutCubic } }
                }

                Icon {
                    anchors.centerIn: parent
                    name: "mic"
                    size: 13
                    color: root.asr.micCheck.status === "silence" ? "#e0837d"
                         : (root.asr.micCheck.status === "signal" ? Design.success
                                                                 : Design.textSecondary)
                }

                MouseArea {
                    id: micArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        root.asr.runMicCheck()
                        App.notify("Checking microphone for one second…")
                    }
                }
            }
        }
    }
}
