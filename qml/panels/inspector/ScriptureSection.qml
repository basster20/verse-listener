import QtQuick
import "../../components"

Section {
    id: root

    property var theme: null

    title: "Scripture"

    Column {
        width: parent.width
        spacing: 8

        FieldLabel { text: "Font family" }

        Select {
            width: parent.width
            options: App.fontOptions
            value: root.theme ? root.theme.fontFamily : ""
            onSelected: root.theme.fontFamily = value
        }

        Text {
            width: parent.width
            visible: root.theme && root.theme.fontFamily !== root.theme.resolvedFontFamily
            wrapMode: Text.WordWrap
            text: "Not installed on this machine — rendering with " + (root.theme ? root.theme.resolvedFontFamily : "")
            color: Design.textTertiary
            font.family: Design.uiFamily
            font.pixelSize: Design.fontCaption
        }
    }

    Column {
        width: parent.width
        spacing: 8

        FieldLabel { text: "Weight" }

        Select {
            width: parent.width
            options: [
                { value: 300, label: "Light" },
                { value: 400, label: "Regular" },
                { value: 500, label: "Medium" },
                { value: 600, label: "SemiBold" },
                { value: 700, label: "Bold" },
                { value: 900, label: "Black" }
            ]
            value: root.theme ? root.theme.fontWeight : 400
            onSelected: root.theme.fontWeight = value
        }
    }

    ValueSlider {
        label: "Size"
        from: 16
        to: 140
        value: root.theme ? root.theme.fontSize : 48
        suffix: " px"
        onMoved: if (root.theme) root.theme.fontSize = value
    }

    ValueSlider {
        label: "Line spacing"
        from: 0.85
        to: 2.6
        stepSize: 0.05
        decimals: 2
        value: root.theme ? root.theme.lineSpacing : 1.25
        onMoved: if (root.theme) root.theme.lineSpacing = value
    }

    ValueSlider {
        label: "Letter spacing"
        from: -3
        to: 16
        stepSize: 0.5
        decimals: 1
        value: root.theme ? root.theme.letterSpacing : 0
        suffix: " px"
        onMoved: if (root.theme) root.theme.letterSpacing = value
    }

    Column {
        width: parent.width
        spacing: 8

        FieldLabel { text: "Text colour" }

        ColorField {
            width: parent.width
            title: "Scripture text colour"
            value: root.theme ? root.theme.textColor : "#ffffff"
            onPicked: root.theme.textColor = color
        }
    }

    Column {
        width: parent.width
        spacing: 8

        FieldLabel { text: "Alignment" }

        Trough {
            iconOnly: true
            segmentHeight: Math.round(36 * Design.uiScale)
            options: [
                { value: 0, icon: "align-left" },
                { value: 1, icon: "align-center" },
                { value: 2, icon: "align-right" }
            ]
            value: root.theme ? root.theme.textAlignment : 1
            onSelected: root.theme.textAlignment = value
        }
    }

    Column {
        width: parent.width
        spacing: 8

        FieldLabel { text: "Text case" }

        Select {
            width: parent.width
            options: [
                { value: 0, label: "As typed" },
                { value: 1, label: "UPPERCASE" },
                { value: 2, label: "lowercase" },
                { value: 3, label: "Title Case" }
            ]
            value: root.theme ? root.theme.textCase : 0
            onSelected: root.theme.textCase = value
        }
    }
}
