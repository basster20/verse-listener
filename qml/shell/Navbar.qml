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

    height: 64
    // VSL shell: flat --dark-150 with a single --dark-250 rule below it.
    // The old gradient plus top highlight was invented elevation.
    color: Design.bgPanel

    Behavior on color { ColorAnimation { duration: 150; easing.type: Easing.OutCubic } }

    // The 780 px reference window cannot hold the wordmark, workspace pills,
    // transport group and five tool buttons at their desktop metrics. Keep
    // every control present, but compress the tool group and hide only the
    // redundant wordmark until there is room for it again.
    readonly property bool compact: width < 960
    readonly property bool showWordmark: width >= 960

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

            Rectangle {
                width: 24
                height: 24
                radius: 7
                color: Design.accent
                anchors.verticalCenter: parent.verticalCenter

                Text {
                    anchors.centerIn: parent
                    text: "VSL"
                    color: "#ffffff"
                    font.family: Design.uiFamily
                    font.pixelSize: 8
                    font.weight: Font.Bold
                }
            }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: "VSL"
                color: Design.textPrimary
                font.family: Design.uiFamily
                font.pixelSize: 15
                font.weight: Font.DemiBold
                font.letterSpacing: -0.45
            }
        }

        Row {
            anchors.verticalCenter: parent.verticalCenter
            // VSL `sk` pill group: h-[44px] gap-[4px].
            spacing: 4

            Repeater {
                model: [
                    { value: "scriptures", label: "Scriptures" },
                    { value: "slides", label: "Slides" }
                ]

                delegate: Item {
                    id: tab
                    required property var modelData

                    readonly property bool active: App.ui.feature === modelData.value
                    readonly property bool hovered: tabArea.containsMouse

                    // VSL workspace tab (`sk`, brand variant): h-[44px]
                    // px-[16px] rounded-[12px], 14 px medium label at -0.42
                    // tracking; the active pill carries the brand fill.
                    width: tabLabel.implicitWidth + 32
                    height: 44
                    anchors.verticalCenter: parent.verticalCenter

                    Rectangle {
                        anchors.fill: parent
                        radius: 12
                        // VSL active pill: 1 px brand-250 edge over a
                        // brand-300 → brand-400 vertical gradient. The earlier
                        // flat accent fill was a VSL simplification.
                        color: tab.active ? Design.accent
                             : tab.hovered ? Design.surface1
                             : "transparent"
                        border.width: tab.active ? 1 : 0
                        border.color: Design.accent
                        gradient: Gradient {
                            GradientStop { position: 0; color: tab.active ? Design.accent : "transparent" }
                            GradientStop { position: 1; color: tab.active ? Design.accentPress : "transparent" }
                        }

                        Behavior on color { ColorAnimation { duration: 150; easing.type: Easing.OutCubic } }
                    }

                    Text {
                        id: tabLabel
                        anchors.centerIn: parent
                        text: tab.modelData.label
                        color: tab.active ? "#ffffff" : (tab.hovered ? Design.textPrimary : Design.textSecondary)
                        font.family: Design.uiFamily
                        font.pixelSize: 14
                        font.weight: Font.Medium
                        font.letterSpacing: -0.42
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

    // ------------------------------------------------------------ centre group
    Row {
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.verticalCenter: parent.verticalCenter
        // VSL transport row: gap-[4px] between LIVE, BLACK and CLEAR.
        spacing: 4

        // VSL transport group (`Bb` LiveButton / `Vb` BlackButton /
        // `Ob` ClearButton): h-[44px] w-[56px] rounded-[8px], 1.5 px border,
        // 6 px padding, 10 px uppercase label at -0.3 tracking, 8 px LIVE dot.
        Item {
            id: liveButton
            width: 56
            height: 44
            anchors.verticalCenter: parent.verticalCenter

            readonly property bool live: App.presentation.liveCount > 0

            Rectangle {
                anchors.fill: parent
                radius: 8
                border.width: 1.5
                border.color: liveButton.live ? Qt.lighter(Design.live, 1.25) : Design.buttonBorder
                color: liveButton.live ? Design.live
                     : liveArea.containsMouse ? Design.surface2 : Design.surface3

                Behavior on color { ColorAnimation { duration: 150; easing.type: Easing.OutCubic } }

                Row {
                    anchors.centerIn: parent
                    spacing: liveButton.live ? 4 : 6

                    Rectangle {
                        width: 8
                        height: 8
                        radius: 4
                        color: "#ffffff"
                        anchors.verticalCenter: parent.verticalCenter
                        opacity: liveButton.live ? 1 : 0.7
                    }

                    Text {
                        text: "LIVE"
                        color: "#ffffff"
                        font.family: Design.uiFamily
                        font.pixelSize: 10
                        font.weight: Font.Medium
                        font.letterSpacing: -0.3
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

                width: 56
                height: 44
                anchors.verticalCenter: parent.verticalCenter

                Rectangle {
                    anchors.fill: parent
                    radius: 8
                    border.width: 1.5
                    // A blacked-out output keeps the brand border, as in the
                    // VSL BlackButton.
                    border.color: action.modelData.value === "black" && App.presentation.blackedCount > 0
                                  ? Design.accent : Design.buttonBorder
                    color: action.modelData.value === "black" && App.presentation.blackedCount > 0
                           ? Design.bgDeep
                           : actionArea.pressed ? Design.surface2
                           : action.hovered ? Qt.lighter(Design.surface3, 1.15)
                           : Design.surface3

                    Behavior on color { ColorAnimation { duration: 150; easing.type: Easing.OutCubic } }
                }

                Text {
                    id: actionLabel
                    anchors.centerIn: parent
                    text: action.modelData.value === "clear" && action.cleared ? "RESTORE" : action.modelData.label
                    color: action.modelData.value === "black" && App.presentation.blackedCount > 0
                           ? Design.accent : Design.textPrimary
                    font.family: Design.uiFamily
                    font.pixelSize: 10
                    font.weight: Font.Medium
                    font.letterSpacing: -0.3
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
            height: 24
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
            height: 24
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
