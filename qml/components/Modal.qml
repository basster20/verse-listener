import QtQuick
import QtQuick.Controls

/*
 * Dimmed sheet used by the Outputs / Alerts / Settings overlays:
 *
 *   scrim   background var(--scrim), 180 ms opacity fade
 *   card    rounded-[20px] border border-[var(--dark-200)] bg-[var(--dark-150)]
 *   header  h-[57px] border-b border-[var(--dark-250)] p-[20px],
 *           title text-[14px] font-medium leading-[18px] tracking-[-0.42px],
 *           close button a bare 16 px glyph
 *   body    px-[20px]
 *   enter   scale .97 -> 1, y 4 -> 0, opacity 0 -> 1 (spring, damping 30)
 *   exit    140 ms
 *
 * VSL previously used a 14 px radius card with a vertical gradient and a 21 px
 * DemiBold title. Both were invented depth; the VSL shell is flat with a
 * single 1 px boundary. The VSL 2 px backdrop blur is not reproduced: a
 * live blur behind a full-window overlay costs a per-frame effect pass and the
 * scrim alone already separates the sheet (documented deviation).
 */
Item {
    id: root

    property string title: ""
    property int cardWidth: 900
    property int cardHeight: 640
    // Optional header accessory (status pill) and pinned footer. Both are empty
    // by default, so the Outputs and Settings sheets keep their existing shape.
    property alias headerExtra: headerExtraSlot.data
    property alias footer: footerSlotContent.data
    property int footerHeight: 0
    default property alias content: body.data

    signal closed()

    // The entrance runs whenever the shell becomes visible; the workspace
    // overlay owner only flips `visible`, exactly as before.
    readonly property bool shown: visible && opacity > 0.01

    Rectangle {
        id: scrim
        anchors.fill: parent
        color: Design.bgDeep
        opacity: 0.78

        Behavior on opacity { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
    }

    // Click-away surface, drawn above the scrim but below the card.
    MouseArea {
        anchors.fill: parent
        onClicked: root.closed()
    }

    Rectangle {
        id: card

        anchors.centerIn: parent
        width: Math.min(root.cardWidth, root.width - 64)
        height: Math.min(root.cardHeight, root.height - 64)
        radius: 20
        border.width: 1
        border.color: Design.surface1
        color: Design.bgPanel
        clip: true

        // VSL enter/exit motion.
        scale: 0.97
        opacity: 0
        y: 4

        states: State {
            name: "open"
            when: root.visible
            PropertyChanges { target: card; scale: 1; opacity: 1; y: 0 }
        }

        transitions: Transition {
            NumberAnimation {
                properties: "scale,opacity,y"
                duration: 200
                easing.type: Easing.OutCubic
            }
        }

        // Colour easing for theme switches, matching the rest of the shell.
        Behavior on color { ColorAnimation { duration: 150; easing.type: Easing.OutCubic } }

        // Swallow clicks inside the sheet so they do not reach the scrim.
        MouseArea { anchors.fill: parent }

        Item {
            id: header
            width: parent.width
            height: 57

            Text {
                id: titleLabel
                anchors.left: parent.left
                anchors.leftMargin: 20
                anchors.verticalCenter: parent.verticalCenter
                text: root.title
                color: Design.textPrimary
                font.family: Design.uiFamily
                font.pixelSize: 14
                font.weight: Font.Medium
                font.letterSpacing: -0.42
            }

            Row {
                id: headerExtraSlot
                anchors.left: titleLabel.right
                anchors.leftMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                height: 24
                spacing: 6
            }

            IconButton {
                anchors.right: parent.right
                anchors.rightMargin: 20
                anchors.verticalCenter: parent.verticalCenter
                icon: "close"
                iconSize: 16
                buttonSize: 24
                tooltip: "Close"
                onClicked: root.closed()
            }

            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: 1
                color: Design.borderSubtle
            }
        }

        Item {
            id: footerSlot
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: root.footerHeight
            visible: root.footerHeight > 0
            clip: true

            Rectangle {
                anchors.top: parent.top
                width: parent.width
                height: 1
                color: Design.borderSubtle
            }

            Item {
                id: footerSlotContent
                anchors.fill: parent
            }
        }

        ScrollView {
            id: scroll
            anchors.top: header.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: footerSlot.top
            clip: true
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

            ScrollBar.vertical: VslScrollBar {
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                anchors.right: parent.right
            }

            Column {
                id: body
                width: Math.max(0, scroll.availableWidth - 40)
                x: 20
                topPadding: 16
                bottomPadding: 20
                spacing: 16
            }
        }
    }
}
