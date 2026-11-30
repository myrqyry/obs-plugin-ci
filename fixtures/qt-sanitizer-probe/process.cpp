#include <QCoreApplication>
#include <QProcess>
int main(int argc,char**argv){
 QCoreApplication app(argc,argv);
 QProcess child;
 child.start("/usr/bin/true",QStringList{});
 return child.waitForFinished(3000)&&child.exitCode()==0?0:1;
}
