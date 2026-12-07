import QtQuick
import QtQuick.Controls
import "../components"
import "../slide"

/*
 * VSL Alerts composer:
 * 718 px panel, 20 px radius, 57 px header, Message editor, Scroll alert row,
 * Scroll speed slider, Background color field and a pinned action footer.
 *
 * VSL keeps its existing session-only overlay and one PresentationService.
 * Two additions are required by the VSL acceptance contract and are deliberate
 * deviations from the VSL modal:
 *   - the live preview band uses the real AlertTicker (the VSL output
 *     marquee), so the operator sees the exact band that will go on air;
 *   - Text colour and Pause/Resume/Stop/Clear are exposed alongside the
 *     VSL Send/Cancel controls.
 *
 * Colour changes write to PresentationService immediately, so the preview and
 * swatch move together. The on-air ticker reads a snapshot taken by Send, so a
 * draft change cannot silently alter a message that is already live; the
 * footer's Restart/Send action applies the draft.
 */
Modal {
    id: root

    title: "Alerts"
    cardWidth: 718
    cardHeight: 800
    footerHeight: 64
    onClosed: App.ui.closeOverlay()

    // The service tracks draft-vs-snapshot style changes; the message being
    // typed is local to the editor until Send, so include it here too.
    readonly property bool previewDiffers: App.presentation.alertActive
        && (App.presentation.alertLiveDiffers
            || alertMessage.text.trim() !== App.presentation.activeAlertText)

    function sendAlert() {
        var message = alertMessage.text.trim()
        if (message === "") {
            App.notify("Write an alert message first")
            return
        }
        if (!App.presentation.configureAlert(message,
                                             App.presentation.alertSpeed,
                                             App.presentation.alertFontSize,
                                             App.presentation.alertBackground,
                                             App.presentation.alertTextColor,
                                             App.presentation.alertScroll,
                                             App.presentation.alertScrollCount)) {
            App.notify("The alert colours are invalid; the previous alert is unchanged")
            return
        }
        App.presentation.startAlert()
        // Status is the header LIVE/PAUSED pill plus the preview's MATCHES ON
        // AIR label; a toast here would cover the pinned footer controls.
    }

    headerExtra: Rectangle {
        width: liveRow.implicitWidth + 16
        height: Math.round(22 * Design.uiScale)
        radius: 11
        color: App.presentation.alertActive ? "#2b1616" : Design.surface1
        border.width: 1
        border.color: App.presentation.alertActive ? "#55ff4848" : Design.surface2

        Row {
            id: liveRow
            anchors.centerIn: parent
            spacing: 6

            Rectangle {
                width: 6
                height: 6
                radius: 3
                color: App.presentation.alertActive
                       ? (App.presentation.alertPaused ? "#e0a37d" : "#ff4848")
                       : Design.textTertiary
                anchors.verticalCenter: parent.verticalCenter
            }

            Text {
                objectName: "alertStatus"
                text: App.presentation.alertActive
                      ? (App.presentation.alertPaused ? "PAUSED" : "LIVE")
                      : "NOT ON AIR"
                color: App.presentation.alertActive
                       ? (App.presentation.alertPaused ? "#e0a37d" : "#ff7a7a")
                       : Design.textTertiary
                font.family: Design.uiFamily
                font.pixelSize: Design.fontMicro
                font.weight: Font.DemiBold
                font.letterSpacing: 0.6
            }
        }
    }

    Column {
        width: parent.width
        spacing: 20

        // ------------------------------------------------------------ message
        Column {
            width: parent.width
            spacing: 12

            Text {
                text: "Message"
                color: Design.textPrimary
                font.family: Design.uiFamily
                font.pixelSize: Design.fontTitle
                font.weight: Font.Medium
                font.letterSpacing: -0.42 * Design.trackingScale
            }

            Rectangle {
                width: parent.width
                // The VSL editor is 140 px at the default 40 px type.
                // Grow it for the operator's chosen type size so a second
                // line is never sliced in half at the viewport edge.
                height: Math.max(140, Math.round(alertMessage.font.pixelSize * 2.4) + 24)
                radius: 8
                color: Design.surface1
                border.width: 1
                border.color: alertMessage.activeFocus ? Design.focusRing : Design.borderSubtle
                Behavior on border.color { ColorAnimation { duration: Design.motionBase; easing.type: Easing.OutCubic } }

                ScrollView {
                    anchors.fill: parent
                    anchors.margins: 12
                    clip: true
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    ScrollBar.vertical: VslScrollBar { }

                    TextArea {
                        id: alertMessage
                        objectName: "alertEditor"
                        color: App.presentation.alertTextColor
                        placeholderText: "Enter message here"
                        placeholderTextColor: Design.textTertiary
                        font.family: App.themes.activeTheme.resolvedFontFamily
                        font.pixelSize: App.presentation.alertFontSize
                        font.weight: Font.Medium
                        wrapMode: TextArea.Wrap
                        selectByMouse: true
                        // Loaded once, not bound to alertText: that property
                        // notifies on every colour/size change, and a live
                        // binding used to overwrite the operator's draft each
                        // time a formatting control was touched.
                        Component.onCompleted: text = App.presentation.alertText
                        background: null
                    }
                }
            }

            // The VSL output marquee, at the operator's real colours,
            // type size, scroll state and speed. It is the same renderer the
            // broadcast canvas uses, not a stylesheet imitation.
            Row {
                width: parent.width
                height: Math.round(18 * Design.uiScale)

                Text {
                    text: "Preview"
                    color: Design.textTertiary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontSmall
                    font.weight: Font.Medium
                    font.letterSpacing: 0.2
                }

                Item { width: Math.max(0, parent.width - previewState.implicitWidth - 90); height: 1 }

                Text {
                    id: previewState
                    anchors.verticalCenter: parent.verticalCenter
                    text: App.presentation.alertActive
                          ? (root.previewDiffers ? "UNSENT CHANGES" : "MATCHES ON AIR")
                          : "DRAFT"
                    color: root.previewDiffers ? "#e0a37d" : Design.textTertiary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontMicro
                    font.weight: Font.DemiBold
                    font.letterSpacing: 0.5
                }
            }

            Rectangle {
                objectName: "alertPreviewBand"
                width: parent.width
                height: Math.max(56, Math.min(160, Math.round(App.presentation.alertFontSize * 1.6)))
                color: App.presentation.alertBackground
                clip: true

                AlertTicker {
                    objectName: "alertPreviewTicker"
                    anchors.fill: parent
                    visible: alertMessage.text.trim() !== ""
                    text: alertMessage.text.trim()
                    family: App.themes.activeTheme.resolvedFontFamily
                    fontSize: App.presentation.alertFontSize
                    speed: App.presentation.alertSpeed
                    paused: App.presentation.alertPaused
                    background: App.presentation.alertBackground
                    textColor: App.presentation.alertTextColor
                    scroll: App.presentation.alertScroll
                    repeatCount: App.presentation.alertScrollCount
                }

                Text {
                    anchors.centerIn: parent
                    visible: alertMessage.text.trim() === ""
                    text: "Enter message here"
                    color: App.presentation.alertTextColor
                    opacity: 0.74
                    font.family: App.themes.activeTheme.resolvedFontFamily
                    font.pixelSize: Design.fontTitle
                    font.weight: Font.Medium
                }
            }
        }

        // -------------------------------------------------------- scroll alert
        Item {
            width: parent.width
            height: Math.round(84 * Design.uiScale)

            Rectangle {
                anchors.top: parent.top
                width: parent.width
                height: 1
                color: Design.borderSubtle
            }

            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: 1
                color: Design.borderSubtle
            }

            Column {
                anchors.left: parent.left
                anchors.leftMargin: 20
                anchors.right: alertScrollToggle.left
                anchors.rightMargin: 20
                anchors.verticalCenter: parent.verticalCenter
                spacing: 4

                Text {
                    text: "Scroll alert"
                    color: Design.textPrimary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontTitle
                    font.weight: Font.Medium
                    font.letterSpacing: -0.42 * Design.trackingScale
                }

                Text {
                    width: parent.width
                    text: "Turn this off to show a static message, instead of a marquee"
                    color: Design.textTertiary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontLabel
                    font.letterSpacing: -0.36 * Design.trackingScale
                    wrapMode: Text.WordWrap
                }
            }

            Toggle {
                id: alertScrollToggle
                objectName: "alertScroll"
                anchors.right: parent.right
                anchors.rightMargin: 20
                anchors.verticalCenter: parent.verticalCenter
                checked: App.presentation.alertScroll
                onToggled: function (checked) {
                    App.presentation.setAlertScroll(checked)
                }
            }
        }

        // ------------------------------------- size, speed and scroll count
        Row {
            width: parent.width
            spacing: 20

            ValueSlider {
                id: alertSize
                objectName: "alertSize"
                width: (parent.width - 40) / 3
                label: "Text size"
                labelSize: Design.fontTitle
                value: App.presentation.alertFontSize
                from: 16
                to: 96
                stepSize: 1
                suffix: " px"
                // The value reaches the shared presentation service on every
                // step, so the pantograph preview changes while dragging.
                onMoved: App.presentation.setAlertFontSize(Math.round(value))
            }

            ValueSlider {
                id: alertSpeed
                objectName: "alertSpeed"
                width: (parent.width - 40) / 3
                label: "Scroll speed"
                labelSize: Design.fontTitle
                value: App.presentation.alertSpeed
                from: 20
                to: 240
                stepSize: 5
                suffix: " px/s"
                enabled: App.presentation.alertScroll
                onMoved: App.presentation.setAlertSpeed(value)
            }

            // VSL "Scroll count": the marquee stops after this many full
            // passes. It is part of the sent snapshot, like speed and colour.
            ValueSlider {
                id: alertScrollCount
                objectName: "alertScrollCount"
                width: (parent.width - 40) / 3
                label: "Scroll count"
                labelSize: Design.fontTitle
                value: App.presentation.alertScrollCount
                from: 1
                to: 50
                stepSize: 1
                suffix: "x"
                enabled: App.presentation.alertScroll
                onMoved: App.presentation.setAlertScrollCount(Math.round(value))
            }
        }

        // ------------------------------------------------------------ colours
        Row {
            width: parent.width
            spacing: 40

            Column {
                width: (parent.width - 40) / 2
                spacing: 12

                Text {
                    text: "Background colour"
                    color: Design.textPrimary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontTitle
                    font.weight: Font.Medium
                    font.letterSpacing: -0.42 * Design.trackingScale
                }

                ColorField {
                    id: alertBackgroundField
                    objectName: "alertBackgroundField"
                    width: parent.width
                    title: "Alert background"
                    value: App.presentation.alertBackground
                    onPicked: function (colour) {
                        App.presentation.setAlertBackground(colour.toString().toUpperCase())
                    }
                }
            }

            Column {
                width: (parent.width - 40) / 2
                spacing: 12

                Text {
                    text: "Text colour"
                    color: Design.textPrimary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontTitle
                    font.weight: Font.Medium
                    font.letterSpacing: -0.42 * Design.trackingScale
                }

                ColorField {
                    id: alertTextColorField
                    objectName: "alertTextColorField"
                    width: parent.width
                    title: "Alert text colour"
                    value: App.presentation.alertTextColor
                    onPicked: function (colour) {
                        App.presentation.setAlertTextColor(colour.toString().toUpperCase())
                    }
                }
            }
        }

        Text {
            width: parent.width
            visible: root.previewDiffers
            text: "The alert on air keeps the colours, size and speed it was sent with. "
                  + "Send again to apply this preview."
            color: "#e0a37d"
            font.family: Design.uiFamily
            font.pixelSize: Design.fontSmall
            wrapMode: Text.WordWrap
        }

        Text {
            width: parent.width
            // At 1366x768 the pinned footer needs the last 30 px; the controls
            // above are all visible and the explanatory note is omitted rather
            // than sliced by the scroll viewport.
            visible: root.height >= 900
            text: "Session-only overlay. It is drawn above the current Scripture and does not replace it; "
                  + "Stop or Clear returns the output to the underlying verse or slide."
            color: Design.textTertiary
            font.family: Design.uiFamily
            font.pixelSize: Design.fontSmall
            lineHeight: 1.3
            wrapMode: Text.WordWrap
        }
    }

    // ---------------------------------------------------------------- footer
    footer: Item {
        anchors.fill: parent

        Row {
            anchors.left: parent.left
            anchors.leftMargin: 20
            anchors.verticalCenter: parent.verticalCenter
            spacing: 8

            AppButton {
                objectName: "alertClear"
                label: "Clear"
                variant: "ghost"
                enabled: App.presentation.alertActive || App.presentation.alertText !== ""
                         || alertMessage.text !== ""
                onClicked: {
                    App.presentation.clearAlert()
                    alertMessage.text = ""
                }
            }

            AppButton {
                objectName: "alertPause"
                label: App.presentation.alertPaused ? "Resume" : "Pause"
                icon: App.presentation.alertPaused ? "play" : "pause"
                enabled: App.presentation.alertActive && App.presentation.alertScroll
                onClicked: App.presentation.pauseAlert()
            }
        }

        Row {
            anchors.right: parent.right
            anchors.rightMargin: 20
            anchors.verticalCenter: parent.verticalCenter
            spacing: 8

            AppButton {
                objectName: "alertStart"
                label: App.presentation.alertActive ? "Restart" : "Send alert"
                icon: "play"
                variant: "primary"
                enabled: alertMessage.text.trim().length > 0
                onClicked: root.sendAlert()
            }

            AppButton {
                objectName: "alertStop"
                label: "Stop alert"
                variant: "danger"
                enabled: App.presentation.alertActive
                onClicked: App.presentation.stopAlert()
            }

            AppButton {
                objectName: "alertClose"
                label: "Close"
                variant: "soft"
                onClicked: root.closed()
            }
        }
    }
}
