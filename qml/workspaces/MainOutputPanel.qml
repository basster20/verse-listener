import QtQuick
import "../components"
import "../slide"

/* VSL "Main Output": channel label, theme name and the 16:9 slide. */
PanelFrame {
    id: root

    title: "Main Output"

    headerRight: Text {
        text: App.themes.activeTheme.themeName.toUpperCase()
        color: Design.textTertiary
        font.family: Design.uiFamily
        font.pixelSize: 10
        font.weight: Font.Medium
        font.letterSpacing: 0.6
    }

    Item {
        anchors.fill: parent
        // VSL body: px-[20px] py-[16px], 20 px gap between the canvas and
        // the control row.
        anchors.leftMargin: 20
        anchors.rightMargin: 20
        anchors.topMargin: 16
        anchors.bottomMargin: 16

        // VSL composition: 16:9 canvas on top, a control strip beneath
        // it. The strip carries VSL's real verse navigation; the VSL
        // primary "Lexicon" action has no VSL equivalent and is not invented.
        Item {
            id: canvasArea
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.bottom: controlRow.top
            anchors.bottomMargin: 20

            Rectangle {
                id: frame
                anchors.centerIn: parent
                width: Math.min(parent.width, parent.height * 16 / 9)
                height: width * 9 / 16
                color: Design.monitorBg
                radius: 12
                clip: true

                readonly property string mode: App.presentation.channel("presentation")
                                                 ? App.presentation.channel("presentation").mode
                                                 : "live"

                TransitioningSlide {
                    anchors.fill: parent
                    theme: App.themes.activeTheme
                    text: App.presentation.text
                    reference: App.presentation.referenceLabel
                    opacity: frame.mode === "live" ? 1 : 0
                }

                Rectangle {
                    anchors.fill: parent
                    visible: frame.mode === "black"
                    color: "#000000"
                }
            }
        }

        Row {
            id: controlRow
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            // VSL control row: 48 px tall, 4 px between the arrows.
            height: 48

            Rectangle {
                width: modeLabel.implicitWidth + 16
                height: 26
                radius: 6
                color: Design.surface1
                border.width: 1
                border.color: Design.borderSubtle
                anchors.verticalCenter: parent.verticalCenter

                Text {
                    id: modeLabel
                    anchors.centerIn: parent
                    text: frame.mode === "black" ? "BLACK"
                          : frame.mode === "clear" ? "CLEAR" : "LIVE"
                    color: Design.textSecondary
                    font.family: Design.uiFamily
                    font.pixelSize: 10
                    font.weight: Font.Medium
                    font.letterSpacing: 0.4
                }
            }

            Row {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                // VSL NavArrowButton: size-[48px] rounded-[12px] with a
                // 20 px chevron, gap-[4px].
                spacing: 4

                IconButton {
                    objectName: "mainOutputPrevious"
                    icon: "chevron-left"
                    tooltip: "Previous verse"
                    buttonSize: 48
                    buttonRadius: 12
                    iconSize: 20
                    onClicked: App.previousVerse()
                }

                IconButton {
                    objectName: "mainOutputNext"
                    icon: "chevron-right"
                    tooltip: "Next verse"
                    buttonSize: 48
                    buttonRadius: 12
                    iconSize: 20
                    onClicked: App.nextVerse()
                }
            }
        }
    }
}
