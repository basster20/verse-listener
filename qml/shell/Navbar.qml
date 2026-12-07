import QtQuick
import QtQuick.Controls
import "../components"

/*
 * Top navigation bar, implemented as the VSL operator shell
 * (shot 15, DESIGN_SPEC §9): 64px tall, --dark-150 surface, 1px --dark-250
 * bottom rule, 16px side padding.
 *
 * Left: VSL wordmark and the Scriptures / Slides workspace pills (the VSL
 * Songs entry is deliberately removed). Centre: LIVE, BLACK, CLEAR. Right: the
 * icon-above-label tool group (Outputs, Themes, Alerts, Help, Settings).
 */
Rectangle {
    id: root

    height: Math.round(64 * Design.uiScale)
    // VSL shell: flat --dark-150 with a single --dark-250 rule below it.
    // The old gradient plus top highlight was invented elevation.
    color: Design.bgPanel

    Behavior on color { ColorAnimation { duration: Design.motionBase; easing.type: Easing.OutCubic } }

    // The 780 px reference window cannot hold the wordmark, workspace pills,
    // transport group and five tool buttons at their desktop metrics. Keep
    // every control present, but compress the tool group and hide only the
    // redundant wordmark until there is room for it again.
    readonly property bool compact: width < Math.round(960 * Design.uiScale)
    readonly property bool showWordmark: !compact

    // The colour theme's pattern, continuous with the panels below it.
    PatternBackdrop {
        objectName: "navbarThemeArt"
        inset: 0
    }

    Rectangle {
        anchors.bottom: parent.bottom
        width: parent.width
        height: 1
        color: Design.borderSubtle
    }

    // ------------------------------------------------------------- left group
    Row {
        anchors.left: parent.left
        anchors.leftMargin: 16
        anchors.verticalCenter: parent.verticalCenter
        spacing: root.compact ? 8 : 16

        Row {
            visible: root.showWordmark
            width: visible ? implicitWidth : 0
            anchors.verticalCenter: parent.verticalCenter
            spacing: 8

            // The LVX mark is the app's label: the same artwork as the
            // application icon (scripts/make_icon.py), so it keeps the brand
            // colours whatever theme the workspace uses. It already spells the
            // name, so no text label repeats it.
            Image {
                objectName: "brandMark"
                width: Math.round(34 * Design.uiScale)
                height: width
                anchors.verticalCenter: parent.verticalCenter
                source: Qt.resolvedUrl("../../assets/icon/lvx-512.png")
                sourceSize.width: width * 2
                sourceSize.height: height * 2
                smooth: true
                mipmap: true
                fillMode: Image.PreserveAspectFit
                Accessible.name: "LVX"
            }
        }

        // N-1.16 segmented workspace switcher: one recessed track and a
        // highlight that slides to the active workspace.  Themes is opened
        // from the tool group, so no tab is highlighted while it is shown.
        Rectangle {
            id: tabTrack
            objectName: "workspaceTabs"
            anchors.verticalCenter: parent.verticalCenter
            width: tabRow.width + 8
            height: Math.round(40 * Design.uiScale)
            radius: 12
            color: Design.bgApp
            border.width: 1
            border.color: Design.borderSubtle

            readonly property Item activeTab: {
                for (let i = 0; i < tabRepeater.count; ++i) {
                    const item = tabRepeater.itemAt(i)
                    if (item && item.active)
                        return item
                }
                return null
            }

            Rectangle {
                id: tabIndicator
                y: 4
                height: parent.height - 8
                radius: 9
                x: tabTrack.activeTab ? tabRow.x + tabTrack.activeTab.x : 4
                width: tabTrack.activeTab ? tabTrack.activeTab.width : 0
                opacity: tabTrack.activeTab ? 1 : 0
                color: Design.surface3
                border.width: 1
                border.color: Design.highlight

                Behavior on x { NumberAnimation { duration: Design.motionSlow; easing.type: Easing.OutQuint } }
                Behavior on width { NumberAnimation { duration: Design.motionSlow; easing.type: Easing.OutQuint } }
                Behavior on opacity { NumberAnimation { duration: Design.motionBase; easing.type: Easing.OutCubic } }

                // Small accent mark under the active label: identity without
                // a full orange block competing with LIVE.
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: 4
                    width: 14
                    height: 2
                    radius: 1
                    color: Design.accent
                }
            }

            Row {
                id: tabRow
                x: 4
                anchors.verticalCenter: parent.verticalCenter
                spacing: 2

                Repeater {
                    id: tabRepeater
                    model: [
                        { value: "scriptures", label: "Scriptures" },
                        { value: "slides", label: "Slides" }
                    ]

                    delegate: Item {
                        id: tab
                        required property var modelData

                        readonly property bool active: App.ui.feature === modelData.value
                        readonly property bool hovered: tabArea.containsMouse

                        width: tabLabel.implicitWidth + 28
                        height: Math.round(32 * Design.uiScale)

                        Rectangle {
                            anchors.fill: parent
                            radius: 9
                            color: Design.surface1
                            opacity: tab.hovered && !tab.active ? 1 : 0
                            Behavior on opacity { NumberAnimation { duration: Design.motionFast; easing.type: Easing.OutCubic } }
                        }

                        Text {
                            id: tabLabel
                            anchors.centerIn: parent
                            anchors.verticalCenterOffset: -1
                            text: tab.modelData.label
                            color: tab.active ? Design.textPrimary
                                 : tab.hovered ? Design.textPrimary : Design.textTertiary
                            font.family: Design.uiFamily
                            font.pixelSize: Design.fontBody
                            font.weight: tab.active ? Font.DemiBold : Font.Medium
                            font.letterSpacing: -0.26 * Design.trackingScale
                            Behavior on color { ColorAnimation { duration: Design.motionBase; easing.type: Easing.OutCubic } }
                        }

                        MouseArea {
                            id: tabArea
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: App.ui.setFeature(tab.modelData.value)
                        }
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------ centre group
    // N-1.16 output control: LIVE, BLACK and CLEAR share one track so they
    // read as a single control for the program output.
    Rectangle {
        objectName: "transportGroup"
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.verticalCenter: parent.verticalCenter
        width: transportRow.width + 8
        height: Math.round(44 * Design.uiScale)
        radius: 12
        color: Design.bgApp
        border.width: 1
        border.color: Design.borderSubtle

    Row {
        id: transportRow
        anchors.centerIn: parent
        spacing: 2

        Item {
            id: liveButton
            width: Math.round(64 * Design.uiScale)
            height: Math.round(36 * Design.uiScale)
            anchors.verticalCenter: parent.verticalCenter

            readonly property bool live: App.presentation.liveCount > 0

            Rectangle {
                anchors.fill: parent
                radius: 9
                color: liveButton.live ? Design.live
                     : liveArea.pressed ? Design.surface2
                     : liveArea.containsMouse ? Design.surface1 : "transparent"
                scale: liveArea.pressed ? Design.pressScale : 1

                Behavior on color { ColorAnimation { duration: Design.motionBase; easing.type: Easing.OutCubic } }
                Behavior on scale { NumberAnimation { duration: Design.motionFast; easing.type: Easing.OutCubic } }

                Row {
                    anchors.centerIn: parent
                    spacing: 6

                    Rectangle {
                        id: liveDot
                        width: 7
                        height: 7
                        radius: 3.5
                        color: liveButton.live ? "#ffffff" : Design.live
                        anchors.verticalCenter: parent.verticalCenter

                        // A slow breathing dot while on air; idle is static so
                        // nothing animates when there is nothing to report.
                        SequentialAnimation on opacity {
                            running: liveButton.live
                            loops: Animation.Infinite
                            alwaysRunToEnd: true
                            NumberAnimation { from: 1; to: 0.35; duration: 900; easing.type: Easing.InOutSine }
                            NumberAnimation { from: 0.35; to: 1; duration: 900; easing.type: Easing.InOutSine }
                        }
                    }

                    Text {
                        text: "LIVE"
                        color: liveButton.live ? "#ffffff" : Design.textPrimary
                        font.family: Design.uiFamily
                        font.pixelSize: Design.fontSmall
                        font.weight: Font.DemiBold
                        font.letterSpacing: 0.4
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
            }

            MouseArea {
                id: liveArea
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: App.goLive()
            }
        }

        Repeater {
            model: [
                { value: "black", label: "BLACK" },
                { value: "clear", label: "CLEAR" }
            ]

            delegate: Item {
                id: action
                required property var modelData

                readonly property bool cleared: App.presentation.clearedCount > 0
                readonly property bool hovered: actionArea.containsMouse
                readonly property bool engaged: modelData.value === "black"
                                                ? App.presentation.blackedCount > 0
                                                : cleared

                width: Math.round(64 * Design.uiScale)
                height: Math.round(36 * Design.uiScale)
                anchors.verticalCenter: parent.verticalCenter

                Rectangle {
                    anchors.fill: parent
                    radius: 9
                    // An engaged BLACK/CLEAR keeps an accent edge so the
                    // operator can see the output is not showing Scripture.
                    border.width: action.engaged ? 1 : 0
                    border.color: Design.accent
                    color: action.engaged ? Design.accentSoft
                         : actionArea.pressed ? Design.surface2
                         : action.hovered ? Design.surface1
                         : "transparent"
                    scale: actionArea.pressed ? Design.pressScale : 1

                    Behavior on color { ColorAnimation { duration: Design.motionBase; easing.type: Easing.OutCubic } }
                    Behavior on scale { NumberAnimation { duration: Design.motionFast; easing.type: Easing.OutCubic } }
                }

                Text {
                    id: actionLabel
                    anchors.centerIn: parent
                    text: action.modelData.value === "clear" && action.cleared ? "RESTORE" : action.modelData.label
                    color: action.engaged ? Design.accent : Design.textSecondary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontSmall
                    font.weight: Font.DemiBold
                    font.letterSpacing: 0.4
                    Behavior on color { ColorAnimation { duration: Design.motionBase; easing.type: Easing.OutCubic } }
                }

                MouseArea {
                    id: actionArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        if (action.modelData.value === "black")
                            App.blackAll()
                        else if (action.cleared)
                            App.restoreAll()
                        else
                            App.clearAll()
                    }
                }
            }
        }
    }
    }

    // ------------------------------------------------------------- right group
    // VSL right-hand row: the icon-above-label buttons sit directly on
    // the navbar surface, separated by 8 px 1 px rules. VSL has no rounded
    // container or gradient behind this group; the old `toolbarToolGroup`
    // rectangle was invented elevation. The objectName stays (on the Row) so
    // the fidelity probe and walkthrough can still measure the group.
    Row {
        objectName: "toolbarToolGroup"
        anchors.right: parent.right
        anchors.rightMargin: 16
        anchors.verticalCenter: parent.verticalCenter
        spacing: 4

        // VSL `$m` separator: 8 px box, 1 px --dark-250 rule.
        Rectangle {
            width: 1
            height: Math.round(24 * Design.uiScale)
            color: Design.borderSubtle
            anchors.verticalCenter: parent.verticalCenter
        }

        Row {
            id: toolsRow
            anchors.verticalCenter: parent.verticalCenter
            spacing: 4

            NavButton {
                icon: "monitor"
                label: "Outputs"
                compact: root.compact
                active: App.ui.overlay === "outputs"
                onClicked: App.ui.openOverlay("outputs")
            }

            NavButton {
                icon: "palette"
                label: "Themes"
                compact: root.compact
                active: App.ui.feature === "themes"
                onClicked: App.ui.setFeature(App.ui.feature === "themes" ? "scriptures" : "themes")
            }

            NavButton {
                icon: "alerts"
                label: "Alerts"
                compact: root.compact
                active: App.ui.overlay === "alerts"
                // Per-theme override; other tools keep the shared token.
                backgroundOverride: App.themes.activeTheme.alertsNavColor
                onClicked: App.ui.openOverlay("alerts")
            }

        }

        // VSL second separator, between the tool group and Help.
        Rectangle {
            width: 1
            height: Math.round(24 * Design.uiScale)
            color: Design.borderSubtle
            anchors.verticalCenter: parent.verticalCenter
        }

        Row {
            anchors.verticalCenter: parent.verticalCenter
            spacing: 4

            NavButton {
                icon: "help"
                label: "Help"
                compact: root.compact
                active: App.ui.overlay === "settings" && App.ui.settingsPage === 4
                onClicked: App.ui.openHelp()
            }

            NavButton {
                icon: "settings"
                label: "Settings"
                compact: root.compact
                active: App.ui.overlay === "settings"
                onClicked: App.ui.openOverlay("settings")
            }
        }
    }
}
