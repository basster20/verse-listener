import QtQuick
import "../components"
import "../slide"

/* VSL preview panel: the same Slide component the outputs use. */
PanelFrame {
    id: root

    title: "Preview"
    // VSL PreviewPanel header: h-[47px], not the transcript's 57 px.
    headerInset: 10

    headerRight: Icon {
        name: "maximize"
        size: 16
        color: Design.textPrimary
    }

    Item {
        anchors.fill: parent
        // VSL body: px-[20px] py-[16px] around a 12 px 16:9 canvas.
        anchors.leftMargin: 20
        anchors.rightMargin: 20
        anchors.topMargin: 16
        anchors.bottomMargin: 16

        Rectangle {
            anchors.fill: parent
            color: Design.monitorBg
            radius: 12
            clip: true

            TransitioningSlide {
                anchors.centerIn: parent
                width: parent.width
                height: width * 9 / 16
                theme: App.themes.activeTheme
                text: App.presentation.text
                reference: App.presentation.referenceLabel
            }
        }
    }
}
