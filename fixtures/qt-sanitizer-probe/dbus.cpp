#include <QApplication>
#include <QWidget>
#include <QTimer>
#include <QDBusConnection>
int main(int argc,char**argv){
 QApplication app(argc,argv);
 auto bus=QDBusConnection::sessionBus();
 QWidget widget;
 widget.show();
 QTimer::singleShot(100,&app,&QApplication::quit);
 return app.exec();
}
