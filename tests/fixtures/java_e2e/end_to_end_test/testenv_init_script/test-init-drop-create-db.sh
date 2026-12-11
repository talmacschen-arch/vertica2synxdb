if [ ! -z ${DROP_CREATE_DB} ] && [ ${DROP_CREATE_DB} -eq 1 ]
then
    echo ""
    echo "drop then create database db1test_hashdata;"
    HOST=192.168.192.233
    PORT=5432
    USER=gpadmin
    PASSWORD=xxxx
    export PGPASSWORD=${PASSWORD}
    
    psql -h ${HOST} -p ${PORT} -U ${USER} -d postgres -c "drop database db1test_hashdata;"
    psql -h ${HOST} -p ${PORT} -U ${USER} -d postgres -c "create database db1test_hashdata;"
    psql -h ${HOST} -p ${PORT} -U ${USER} -d db1test_hashdata -a -f testenv_init_script/db_init.sql
    psql -h ${HOST} -p ${PORT} -U ${USER} -d db1test_hashdata -a -f testenv_init_script/db_init_hdfs.sql

else
    echo ""
    echo "ignore: drop then create database db1test_hashdata;"
fi

echo ""
echo "rm -rf test_run_result;  mkdir test_run_result; "
echo ""
rm -rf test_run_result; mkdir test_run_result;


